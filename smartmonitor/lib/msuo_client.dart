import 'dart:convert';
import 'package:flutter/widgets.dart';
import 'package:http/http.dart' as http;

// Runtime observer contract. Never serialized.
abstract class Observer {
  void update(String id);
}

class Notifier {
  final Map<String, Set<Observer>> _observers = {};

  void subscribe(String id, Observer observer) {
    if (!_observers.containsKey(id)) {
      _observers[id] = <Observer>{};
    }
    _observers[id]!.add(observer);
  }

  void unsubscribe(String id, Observer observer) {
    final observers = _observers[id];
    if (observers == null) return;
    observers.remove(observer);
    if (observers.isEmpty) _observers.remove(id);
  }

  void notify(String id) {
    final observers = _observers[id];
    if (observers == null) return;
    for (final observer in List<Observer>.of(observers)) {
      observer.update(id);
    }
  }
}

// Recursive DUP. Values must be JSON scalars; nested data uses children.
class Data {
  final String id;
  final String type;
  Object? _value;
  final List<Data> _children;
  LiveJSON? _owner;

  Data(this.id, this.type, Object? value, [List<Data>? children])
      : _value = value,
        _children = List<Data>.of(children ?? <Data>[]) {
    _validateValue(value);
  }

  static void _validateValue(Object? value) {
    if (value != null && value is! String && value is! num && value is! bool) {
      throw ArgumentError('Use children for structured values.');
    }
    if (value is double && !value.isFinite) {
      throw ArgumentError('Non-finite JSON number.');
    }
  }

  Object? get value { return _value; }
  set value(Object? value) {
    _validateValue(value);
    if (_value == value) return;
    _value = value;
    _owner?._changed(id);
  }

  List<Data> get children { return List<Data>.unmodifiable(_children); }

  factory Data.fromJson(Map<String, dynamic> json) {
    final children = <Data>[];
    for (final child in (json['children'] as List? ?? [])) {
      children.add(Data.fromJson(Map<String, dynamic>.from(child as Map)));
    }
    return Data(json['id'] as String, json['type'] as String,
        json['value'], children);
  }

  Map<String, dynamic> toJson() {
    final children = <Map<String, dynamic>>[];
    for (final child in _children) {
      children.add(child.toJson());
    }
    return {'id': id, 'type': type, 'value': value, 'children': children};
  }
}

class LiveJSON {
  Data _root;
  Data get root { return _root; }
  final Notifier notifier = Notifier();
  final Map<String, Data> _nodes = {};
  final Map<String, String> _parents = {};
  final Set<String> _pending = {};
  int _batchDepth = 0;

  LiveJSON(Data root) : _root = root {
    _validateTree(root, <String>{});
    _attach(root, null);
  }

  void _validateTree(Data node, Set<String> ids) {
    if (node._owner != null || !ids.add(node.id)) {
      throw ArgumentError('Duplicate ID or already owned node: ${node.id}');
    }
    for (final child in node._children) {
      _validateTree(child, ids);
    }
  }

  void _attach(Data node, String? parent) {
    _nodes[node.id] = node;
    node._owner = this;
    if (parent != null) _parents[node.id] = parent;
    for (final child in node._children) {
      _attach(child, node.id);
    }
  }

  void _detach(Data node) {
    for (final child in node._children) {
      _detach(child);
    }
    _nodes.remove(node.id);
    _parents.remove(node.id);
    node._owner = null;
    _pending.add(node.id);
  }

  Data resolve(String id) {
    final node = _nodes[id];
    if (node == null) throw StateError('Unknown DUP ID: $id');
    return node;
  }

  // Find the nearest strict ancestor whose type is page.
  String resolvePage(String id) {
    resolve(id);
    String? parentId = _parents[id];
    while (parentId != null) {
      final parent = resolve(parentId);
      if (parent.type.toLowerCase() == 'page') {
        return parent.id;
      }
      parentId = _parents[parentId];
    }
    throw StateError('No page ancestor for DUP: $id');
  }

  Data? find(String id) { return _nodes[id]; }
  Object? getValue(String id) { return resolve(id).value; }
  void setValue(String id, Object? value) { resolve(id).value = value; }

  void subscribe(String id, Observer observer) {
    notifier.subscribe(id, observer);
  }

  void unsubscribe(String id, Observer observer) {
    notifier.unsubscribe(id, observer);
  }

  void _changed(String id) {
    String? current = id;
    while (current != null) {
      _pending.add(current);
      current = _parents[current];
    }
    if (_batchDepth == 0) _flush();
  }

  void _flush() {
    final ids = List<String>.of(_pending);
    _pending.clear();
    for (final id in ids) { notifier.notify(id); }
  }

  void _collectIds(Data node, Set<String> ids) {
    ids.add(node.id);
    for (final child in node._children) { _collectIds(child, ids); }
  }

  // Full subtree snapshot replacement. Stable IDs preserve subscriptions.
  // Validate before mutation; notify only after the entire update.
  void replaceSubtree(Data incoming) {
    final target = resolve(incoming.id);
    if (target.type != incoming.type) {
      throw StateError('Target type mismatch: ${incoming.id}');
    }
    final newIds = <String>{};
    _validateTree(incoming, newIds);
    final oldIds = <String>{};
    _collectIds(target, oldIds);
    for (final id in newIds) {
      if (_nodes.containsKey(id) && !oldIds.contains(id)) {
        throw StateError('ID collision outside target subtree: $id');
      }
    }
    _batchDepth++;
    try {
      final parentId = _parents[target.id];
      final parent = parentId == null ? null : resolve(parentId);
      final position = parent?._children.indexOf(target);
      _detach(target);
      if (parent == null) {
        _root = incoming;
      } else {
        parent._children[position!] = incoming;
      }
      _attach(incoming, parentId);
      _pending.addAll(newIds);
      _changed(target.id);
    } finally {
      _batchDepth--;
      if (_batchDepth == 0) _flush();
    }
  }

  // Remove a complete DUP subtree and notify its observers and ancestors.
  void removeSchema(String id) {
    final target = resolve(id);
    final parentId = _parents[id];
    if (parentId == null) {
      throw StateError('Cannot remove the global schema root.');
    }
    final parent = resolve(parentId);
    _batchDepth++;
    try {
      parent._children.remove(target);
      _detach(target);
      _changed(parentId);
    } finally {
      _batchDepth--;
      if (_batchDepth == 0) _flush();
    }
  }

  // Deserialize a fresh DUP and replace the subtree identified by its root ID.
  void modifySchema(Object json) {
    final decoded = json is String ? jsonDecode(json) : json;
    if (decoded is! Map) {
      throw ArgumentError('Subschema must be a JSON object.');
    }
    final incoming = Data.fromJson(Map<String, dynamic>.from(decoded));
    replaceSubtree(incoming);
  }

  // Accept a JSON string or an already decoded JSON object.
  // Preserve the LiveJSON instance and all ID-based subscriptions.
  void setGlobalSchema(Object json) {
    final decoded = json is String ? jsonDecode(json) : json;
    if (decoded is! Map) {
      throw ArgumentError('Global schema must be a JSON object.');
    }
    final incoming = Data.fromJson(Map<String, dynamic>.from(decoded));
    final newIds = <String>{};
    _validateTree(incoming, newIds);

    _batchDepth++;
    try {
      _detach(_root);
      _root = incoming;
      _attach(incoming, null);
      _pending.addAll(newIds);
    } finally {
      _batchDepth--;
      if (_batchDepth == 0) _flush();
    }
  }

  String serialize(String id) {
    return jsonEncode(resolve(id).toJson());
  }

  factory LiveJSON.fromJson(String json) {
    return LiveJSON(Data.fromJson(
        Map<String, dynamic>.from(jsonDecode(json) as Map)));
  }

  Map<String, dynamic> toJson() { return root.toJson(); }
}

class MetadataPool {
  final Map<String, String> _entries = {};

  void register(String id, String json) {
    _entries[id] = json;
  }

  void setDictionary(Object json) {
    final decoded = json is String ? jsonDecode(json) : json;
    if (decoded is! Map) {
      throw ArgumentError('Expected a metadata dictionary.');
    }
    final entries = <String, String>{};
    for (final entry in decoded.entries) {
      if (entry.key is! String) {
        throw ArgumentError('Expected a string ID.');
      }
      final value = entry.value;
      entries[entry.key as String] = value is String ? value : jsonEncode(value);
    }
    _entries.clear();
    _entries.addAll(entries);
  }

  String resolve(String id) {
    final metadata = _entries[id];
    if (metadata == null) throw StateError('Missing metadata: $id');
    return metadata;
  }

  void remove(String id) {
    _entries.remove(id);
  }
}

class Ingress {
  final LiveJSON liveJSON;
  Ingress(this.liveJSON);

  void receive(Map<String, dynamic> response) {
    final payload = response.containsKey('data') ? response['data'] : response;
    if (payload == null) {
      throw ArgumentError('Missing response DUP.');
    }
    liveJSON.modifySchema(payload);
  }
}

// Client-owned, in-memory token storage.
class Storage {
  String _token = '';

  String getToken() {
    return _token;
  }

  void saveToken(String token) {
    _token = token;
  }
}

class Egress {
  final LiveJSON liveJSON;
  final MetadataPool metadataPool;
  final Uri endpoint;
  final http.Client transport;

  final Storage storage;

  Egress(this.liveJSON, this.metadataPool, this.endpoint, this.transport,
      this.storage);

  Future<Map<String, dynamic>> send(String id) async {
    final data = liveJSON.resolve(id);
    final metadata = metadataPool.resolve(id);
    final token = storage.getToken();
    final pageId = liveJSON.resolvePage(id);
    final payload = '{"data":${jsonEncode(data.toJson())},'
        '"metadata":$metadata}';
    final response = await transport.post(endpoint,
        headers: {
          'Content-Type': 'application/json',
          'auth-token': token,
          'page': pageId
        },
        body: payload).timeout(const Duration(seconds: 30));
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw StateError('MSUO HTTP error: ${response.statusCode}');
    }
    return Map<String, dynamic>.from(jsonDecode(response.body) as Map);
  }
}

class MSUOClient {
  final LiveJSON liveJSON;
  final MetadataPool metadataPool = MetadataPool();
  final Storage storage = Storage();
  final http.Client _transport = http.Client();
  late final Ingress ingress;
  late final Egress egress;
  bool _busy = false;

  MSUOClient(Data root, Uri endpoint) : liveJSON = LiveJSON(root) {
    ingress = Ingress(liveJSON);
    egress = Egress(liveJSON, metadataPool, endpoint, _transport, storage);
  }

  // Initialize without requiring the caller to construct a Data tree.
  MSUOClient.empty(Uri endpoint)
      : this(Data('__msuo_uninitialized__', 'object', null), endpoint);

  void setGlobalSchema(Object json) {
    if (_busy) {
      throw StateError('Cannot replace schema while a request is in progress.');
    }
    liveJSON.setGlobalSchema(json);
  }

  void modifySchema(Object json) {
    if (_busy) {
      throw StateError('Cannot modify schema while a request is in progress.');
    }
    liveJSON.modifySchema(json);
  }

  void removeSchema(String id) {
    if (_busy) {
      throw StateError('Cannot remove schema while a request is in progress.');
    }
    liveJSON.removeSchema(id);
  }

  void setMetadataDictionary(Object json) {
    metadataPool.setDictionary(json);
  }

  void setMetadata(String id, String json) {
    metadataPool.register(id, json);
  }

  void removeMetadata(String id) {
    metadataPool.remove(id);
  }

  Future<void> send(String id) async {
    await execute(id);
  }

  // Minimal preview: one request in flight per client.
  Future<void> execute(String id) async {
    if (_busy) throw StateError('A request is already in progress.');
    _busy = true;
    try {
      final response = await egress.send(id);
      ingress.receive(response);
    } finally {
      _busy = false;
    }
  }

  void dispose() { _transport.close(); }
}

// Reusable Flutter adapter. Subclass or supply a named builder function.
typedef MSUOBuilder = Widget Function(BuildContext context, Data? data);

class MSUOComponent extends StatefulWidget {
  final LiveJSON liveJSON;
  final String id;
  final MSUOBuilder builder;

  const MSUOComponent(this.liveJSON, this.id, this.builder, {super.key});

  @override
  State<MSUOComponent> createState() { return _MSUOComponentState(); }
}

class _MSUOComponentState extends State<MSUOComponent> implements Observer {
  @override
  void initState() {
    super.initState();
    widget.liveJSON.subscribe(widget.id, this);
  }

  @override
  void didUpdateWidget(covariant MSUOComponent oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.liveJSON != widget.liveJSON || oldWidget.id != widget.id) {
      oldWidget.liveJSON.unsubscribe(oldWidget.id, this);
      widget.liveJSON.subscribe(widget.id, this);
    }
  }

  @override
  void update(String id) {
    if (mounted) setState(refresh);
  }

  void refresh() { /* Rebuild reads current LiveJSON state. */ }

  @override
  Widget build(BuildContext context) {
    return widget.builder(context, widget.liveJSON.find(widget.id));
  }

  @override
  void dispose() {
    widget.liveJSON.unsubscribe(widget.id, this);
    super.dispose();
  }
}

// Example presentation adapter, not part of the transport protocol.
Widget buildBalance(BuildContext context, Data? data) {
  return Text(data?.value?.toString() ?? '');
}