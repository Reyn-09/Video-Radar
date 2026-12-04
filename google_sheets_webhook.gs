/**
 * 100% Free Google Sheets Webhook (Zero GCP / Zero OAuth Setup)
 * 1. Create a new Google Sheet -> Extensions -> Apps Script.
 * 2. Paste this entire file and click Save.
 * 3. Click Deploy -> New deployment -> Web app:
 *    - Execute as: Me
 *    - Who has access: Anyone
 * 4. Copy the Web App URL and add it as GitHub Secret: GSHEET_WEBHOOK_URL
 */
function doPost(e) {
  var sheet = SpreadsheetApp.getActiveSpreadsheet().getActiveSheet();
  var headers = [
    "Date", "Score", "Niche", "Platform", "Source", "Title",
    "Duration (s)", "Views / Upvotes", "Comments", "Velocity / hr",
    "Recommended Format", "Hook Starter", "URL", "Status"
  ];

  if (sheet.getLastRow() === 0) {
    sheet.appendRow(headers);
    sheet.getRange(1, 1, 1, headers.length).setFontWeight("bold");
    sheet.setFrozenRows(1);
  }

  var payload = JSON.parse(e.postData.contents);
  var rows = payload.rows || [];

  rows.forEach(function(r) {
    sheet.appendRow([
      r.date, r.score, r.niche, r.platform, r.source, r.title,
      r.duration_sec, r.views_or_upvotes, r.comments, r.velocity_per_hr,
      r.format, r.hook_starter, r.url, r.status || "New"
    ]);
  });

  return ContentService
    .createTextOutput(JSON.stringify({ status: "ok", appended: rows.length }))
    .setMimeType(ContentService.MimeType.JSON);
}
