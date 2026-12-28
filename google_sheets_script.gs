/**
 * كود Google Apps Script لربط NABIH (نبيه) مع Google Sheets مجاناً 100%
 * طريقة التفعيل:
 * 1. افتح Google Sheet جديد
 * 2. من القائمة: Extensions > Apps Script
 * 3. امسح أي كود موجود والصق الكود ده كله
 * 4. اضغط Deploy > New deployment > Select type: Web app
 * 5. Execute as: Me  |  Who has access: Anyone
 * 6. اضغط Deploy وانسخ الـ Web app URL وحطه في nabih_ai/.env عند GOOGLE_SHEETS_WEBHOOK_URL
 */

function doPost(e) {
  try {
    var payload = JSON.parse(e.postData.contents || '{}');
    var sheetName = payload.sheet || 'Logs';
    var data = payload.data || {};

    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var sheet = ss.getSheetByName(sheetName);
    if (!sheet) {
      sheet = ss.insertSheet(sheetName);
    }

    var keys = Object.keys(data);
    if (sheet.getLastRow() === 0) {
      var headers = ['timestamp'].concat(keys);
      sheet.appendRow(headers);
    }

    var row = [new Date().toISOString()];
    for (var i = 0; i < keys.length; i++) {
      row.push(data[keys[i]] !== undefined ? String(data[keys[i]]) : '');
    }
    sheet.appendRow(row);

    return ContentService
      .createTextOutput(JSON.stringify({ ok: true, sheet: sheetName }))
      .setMimeType(ContentService.MimeType.JSON);
  } catch (err) {
    return ContentService
      .createTextOutput(JSON.stringify({ ok: false, error: String(err) }))
      .setMimeType(ContentService.MimeType.JSON);
  }
}
