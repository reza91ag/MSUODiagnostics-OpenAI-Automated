using Google.Cloud.Firestore;
var builder = WebApplication.CreateBuilder(new WebApplicationOptions { Args = args, ContentRootPath = AppContext.BaseDirectory });
builder.WebHost.UseUrls("http://127.0.0.1:9000");
builder.Services.AddSingleton(FirestoreDb.Create("msuo-community-licensemanager"));
var app = builder.Build();
app.Use(async (ctx,next) => { ctx.Response.Headers.CacheControl = "no-store"; ctx.Response.Headers["X-Content-Type-Options"]="nosniff"; await next(); });
app.UseDefaultFiles();
app.UseStaticFiles();
app.MapGet("/health", () => Results.Ok(new { status = "running" }));
app.MapGet("/api/activity", async (FirestoreDb db, CancellationToken ct) => {
    var rows = new List<Activity>();
    foreach (var edition in new[] {"DeveloperPreview","CommunityEdition"}) {
        var snapshot = await db.Collection(edition).Select("email","issuedAt","lastUsedUtc","usageCount").GetSnapshotAsync(ct);
        foreach (var doc in snapshot.Documents) {
            if (!doc.TryGetValue<Timestamp>("issuedAt", out var issued)) continue;
            var email = doc.TryGetValue<string>("email",out var e) ? e : "";
            var at = email.LastIndexOf('@');
            var masked = at >= 0 && at < email.Length-1 ? "*****"+email[at..] : "*****";
            rows.Add(new Activity(masked,edition,issued.ToDateTime(),doc.TryGetValue<Timestamp>("lastUsedUtc",out var used) ? used.ToDateTime() : null,doc.TryGetValue<long>("usageCount",out var count) ? count : 0));
        }
    }
    var now = DateTime.UtcNow;
    return Results.Ok(new { total=rows.Count, activated=rows.Count(r=>r.UsageCount>0 || r.LastUsedUtc!=null), active24h=rows.Count(r=>r.LastUsedUtc>=now.AddDays(-1)), heartbeats=rows.Sum(r=>r.UsageCount), updatedUtc=now, rows=rows.OrderByDescending(r=>r.LastUsedUtc).ThenByDescending(r=>r.IssuedAt) });
});
app.Run();
record Activity(string Email,string Edition,DateTime IssuedAt,DateTime? LastUsedUtc,long UsageCount);
