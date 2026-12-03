/**
 * Auto-sort Google Sheet by Score column when edits happen.
 *
 * To install:
 * 1. Open your Google Sheet
 * 2. Extensions > Apps Script
 * 3. Paste this code
 * 4. Save (Ctrl+S)
 * 5. Run onEdit once manually to grant permissions
 *
 * The sheet will now auto-sort by Score (descending) whenever any cell is edited.
 */

function onEdit(e) {
  // Only run on the main sheet (adjust name if needed)
  const sheet = e.source.getActiveSheet();
  if (sheet.getName() !== 'Dana' && sheet.getName() !== 'Sheet1') {
    return;
  }

  // Debounce - don't sort if we just sorted
  const props = PropertiesService.getScriptProperties();
  const lastSort = props.getProperty('lastSort');
  const now = new Date().getTime();
  if (lastSort && (now - parseInt(lastSort)) < 5000) {
    return; // Don't sort more than once per 5 seconds
  }

  sortByScore(sheet);
  props.setProperty('lastSort', now.toString());
}

function sortByScore(sheet) {
  // Find the Score column
  const headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];
  const scoreCol = headers.indexOf('Score') + 1;

  if (scoreCol === 0) {
    return; // No Score column found
  }

  // Get data range (excluding header)
  const lastRow = sheet.getLastRow();
  if (lastRow <= 1) return;

  const dataRange = sheet.getRange(2, 1, lastRow - 1, sheet.getLastColumn());

  // Sort by Score descending
  dataRange.sort({column: scoreCol, ascending: false});
}

// Manual trigger to sort now
function sortNow() {
  const sheet = SpreadsheetApp.getActiveSpreadsheet().getActiveSheet();
  sortByScore(sheet);
}
