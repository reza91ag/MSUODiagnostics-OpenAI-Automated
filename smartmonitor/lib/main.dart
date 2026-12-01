import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'msuo_client.dart';
Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final client = MSUOClient.empty(Uri.base.resolve('/api'));
  client.setGlobalSchema(await rootBundle.loadString('assets/LiveJSON.json'));
  client.setMetadataDictionary(await rootBundle.loadString('assets/Metadata.json'));
  runApp(MaterialApp(debugShowCheckedModeBanner:false,title:'SmartMonitor',theme:ThemeData(colorSchemeSeed:Colors.teal,brightness:Brightness.dark,useMaterial3:true),home:Monitor(client)));
}
class Monitor extends StatefulWidget {
  final MSUOClient client;
  const Monitor(this.client,{super.key});
  @override State<Monitor> createState(){return MonitorState();}
}
class MonitorState extends State<Monitor> {
  int page=0;
  bool busy=false;
  final name=TextEditingController();
  final interval=TextEditingController();
  LiveJSON get live {return widget.client.liveJSON;}
  @override void initState(){super.initState();interval.text=live.getValue('RefreshInterval').toString();}
  void redraw(){}
  void select(int index){page=index;setState(redraw);}
  Future<bool> send(String id) async {
    if(busy)return false;
    busy=true;setState(redraw);
    try {await widget.client.send(id);return true;}
    catch(error){if(mounted)ScaffoldMessenger.of(context).showSnackBar(SnackBar(content:Text(error.toString())));return false;}
    finally{busy=false;if(mounted)setState(redraw);}
  }
  Future<void> refresh() async {await send('RefreshDashboard');}
  Future<void> add() async {if(name.text.trim().isEmpty)return;live.setValue('NewDeviceName',name.text.trim());if(await send('AddDevice')&&mounted)name.clear();}
  Future<void> save() async {final n=int.tryParse(interval.text);if(n==null||n<=0)return;live.setValue('RefreshInterval',n);await send('SettingsForm');}
  void toggle(bool value){live.setValue('NotificationsEnabled',value);}
  Widget metric(String title,String value,IconData icon){return Card(child:ListTile(leading:Icon(icon,color:Colors.tealAccent),title:Text(title),subtitle:Text(value,style:Theme.of(context).textTheme.headlineMedium)));}
  Widget temperature(BuildContext context,Data? data){return metric('Temperature','${data?.value} °C',Icons.thermostat);}
  Widget humidity(BuildContext context,Data? data){return metric('Humidity','${data?.value} %',Icons.water_drop);}
  Widget status(BuildContext context,Data? data){return metric('System status','${data?.value}',Icons.monitor_heart);}
  Widget devices(BuildContext context,Data? data){final rows=<Widget>[];for(final device in data?.children??<Data>[]){String label=device.id;bool online=false;for(final field in device.children){if(field.id.endsWith('_Name'))label=field.value.toString();if(field.id.endsWith('_Online'))online=field.value==true;}rows.add(Card(child:ListTile(leading:const Icon(Icons.sensors),title:Text(label),subtitle:Text(device.id),trailing:Text(online?'Online':'Offline'))));}return Column(children:rows);}
  Widget notifications(BuildContext context,Data? data){return SwitchListTile(title:const Text('Notifications enabled'),value:data?.value==true,onChanged:busy?null:toggle);}
  Widget dashboard(){return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[const Text('Live measurements',style:TextStyle(fontSize:24)),MSUOComponent(live,'Temperature',temperature),MSUOComponent(live,'Humidity',humidity),MSUOComponent(live,'SystemStatus',status),FilledButton(onPressed:busy?null:refresh,child:const Text('Refresh dashboard'))]);}
  Widget devicePage(){return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[const Text('Connected devices',style:TextStyle(fontSize:24)),MSUOComponent(live,'DeviceList',devices),TextField(controller:name,enabled:!busy,decoration:const InputDecoration(labelText:'New device name')),FilledButton(onPressed:busy?null:add,child:const Text('Add device'))]);}
  Widget settings(){return Column(crossAxisAlignment:CrossAxisAlignment.stretch,children:[TextField(controller:interval,enabled:!busy,keyboardType:TextInputType.number,decoration:const InputDecoration(labelText:'Refresh interval (seconds)')),MSUOComponent(live,'NotificationsEnabled',notifications),FilledButton(onPressed:busy?null:save,child:const Text('Save settings'))]);}
  @override Widget build(BuildContext context){final pages=[dashboard(),devicePage(),settings()];return Scaffold(appBar:AppBar(title:const Text('SmartMonitor / Industrial monitoring')),body:Center(child:ConstrainedBox(constraints:const BoxConstraints(maxWidth:850),child:SingleChildScrollView(padding:const EdgeInsets.all(24),child:pages[page]))),bottomNavigationBar:NavigationBar(selectedIndex:page,onDestinationSelected:select,destinations:const [NavigationDestination(icon:Icon(Icons.dashboard),label:'Dashboard'),NavigationDestination(icon:Icon(Icons.sensors),label:'Devices'),NavigationDestination(icon:Icon(Icons.settings),label:'Settings')]));}
  @override void dispose(){name.dispose();interval.dispose();widget.client.dispose();super.dispose();}
}
