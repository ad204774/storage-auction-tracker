/**
 * Shared stars + notes for chimplockers.com (Google Apps Script web app).
 *
 * Setup (one time, about 5 minutes):
 *  1. Create a new Google Sheet (any name, e.g. "Chimp Lockers notes").
 *  2. Extensions -> Apps Script. Delete what's there, paste this whole file.
 *  3. Change TEAM_CODE below to a secret word you and Chad will both type on the site.
 *     Put your two email addresses in ALERTS.
 *  4. Deploy -> New deployment -> type "Web app". Execute as: Me. Who has access: Anyone.
 *     Click Deploy, approve the Google permissions, and copy the Web app URL.
 *  5. Put that URL in config.toml as notes_url (or send it to Claude).
 *
 * Updating to a newer version of this file (keeps the same URL):
 *  1. Copy your TEAM_CODE and ALERTS lines somewhere first.
 *  2. Select all in Apps Script, paste the new file, put your TEAM_CODE and ALERTS back, Save.
 *  3. Deploy -> Manage deployments -> pencil icon -> Version: "New version" -> Deploy.
 */
const TEAM_CODE = "change-me";
const ALERTS = {
  // each person's name on the site -> THEIR OWN email; a note emails everyone else
  // "Chucky": "chucky@example.com",
  // "Gimp": "gimp@example.com",
};
const SITE = "https://chimplockers.com";

function sheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName("Notes");
  if (!sh) {
    sh = ss.insertSheet("Notes");
    sh.appendRow(["id", "star", "note", "by", "at", "snap"]);
    sh.getRange("C:C").setNumberFormat("@");
  }
  return sh;
}

function out_(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}

function doGet(e) {
  if ((e.parameter.key || "") !== TEAM_CODE) return out_({ok: false});
  if (e.parameter.log) return out_({ok: true, v: 2, units: logRows_("Units"), sales: logRows_("Sales")});
  const rows = sheet_().getDataRange().getValues().slice(1);
  const notes = {};
  rows.forEach(r => {
    if (!r[0]) return;
    let snap = null;
    try { snap = r[5] ? JSON.parse(r[5]) : null; } catch (err) {}
    notes[r[0]] = {
      star: r[1] === true || r[1] === "TRUE",
      note: String(r[2] || ""),
      by: String(r[3] || ""),
      at: r[4] instanceof Date ? r[4].toISOString() : String(r[4] || ""),
      snap: snap,
    };
  });
  return out_({ok: true, notes: notes});
}

function doPost(e) {
  const b = JSON.parse(e.postData.contents);
  if (b.key !== TEAM_CODE) return out_({ok: false});
  if (b.action === "send") {  // the site's Send button: email this auction to the other person
    const to = Object.keys(ALERTS).filter(n => n !== b.by).map(n => ALERTS[n]).join(",");
    const s = b.snap || {};
    if (to) MailApp.sendEmail({
      to: to,
      subject: `${b.by} sent you an auction: ${s.fac || "storage auction"}`,
      body: `${b.by} thinks you should look at this one${b.note ? ":\n\n" + b.note : "."}\n\n${s.fac || ""}, ${s.city || ""} · ${s.size || ""} · bid $${s.bid == null ? "?" : s.bid}` +
        (s.end ? `\nEnds ${Utilities.formatDate(new Date(s.end), "America/Los_Angeles", "EEE MMM d, h:mm a")}` : "") +
        `\n${s.txt || ""}\n\nListing: ${s.url || ""}\n\nAll watched auctions: ${SITE}/#w=1`,
    });
    return out_({ok: true, sent: !!to});
  }
  if (b.action === "logsave" || b.action === "logdel") return out_(logWrite_(b));
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  let oldNote = "";
  try {
    const sh = sheet_();
    const last = sh.getLastRow();
    const ids = last > 0 ? sh.getRange(1, 1, last, 1).getValues().map(r => r[0]) : [];
    const i = ids.indexOf(b.id);
    if (i > 0) oldNote = String(sh.getRange(i + 1, 3).getValue() || "");
    const row = [b.id, !!b.star, String(b.note || ""), String(b.by || ""), new Date().toISOString(), b.snap ? JSON.stringify(b.snap) : ""];
    if (i > 0) sh.getRange(i + 1, 1, 1, 6).setValues([row]);
    else sh.appendRow(row);
  } finally {
    lock.releaseLock();
  }
  const to = Object.keys(ALERTS).filter(n => n !== b.by).map(n => ALERTS[n]).join(",");
  if (to && b.note && b.note !== oldNote) {
    const s = b.snap || {};
    MailApp.sendEmail({
      to: to,
      subject: `${b.by} added a note: ${s.fac || "storage auction"}`,
      body: `${b.by} wrote:\n\n${b.note}\n\n${s.fac || ""}, ${s.city || ""} · ${s.size || ""} · bid $${s.bid == null ? "?" : s.bid}\n${s.url || ""}\n\nAll watched auctions: ${SITE}/#w=1`,
    });
  }
  return out_({ok: true});
}

/**
 * Buy & resale log (chimplockers.com/log.html): one row per unit bought ("Units" tab)
 * and one row per item sold ("Sales" tab). You can also read or fix rows right in the Sheet.
 * The header row decides the columns: when the site sends a field the Sheet doesn't have yet,
 * a new column is added at the right, so new site fields don't need a script update.
 */
const LOG_COLS = {
  Units: ["id", "bought", "facility", "city", "size", "paid", "fees", "dump", "hours", "link", "notes", "by", "at",
          "miles", "trips", "start", "end"],
  Sales: ["id", "unit", "date", "item", "price", "where", "by", "at",
          "status", "ask", "listed", "link", "notes"],  // price = sold for after fees; date = date sold
};

function logSheet_(name) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName(name);
  if (!sh) {
    sh = ss.insertSheet(name);
    sh.appendRow(LOG_COLS[name]);
    sh.setFrozenRows(1);
    sh.getRange("A:Z").setNumberFormat("@");
  }
  return sh;
}

function logHead_(sh) {
  const n = sh.getLastColumn();
  return n ? sh.getRange(1, 1, 1, n).getValues()[0].map(String) : [];
}

// One line per row removed on the site: when, who, which tab, the main details, and the whole row
// (as text) so it can be pasted back. The site never reads this tab; it's only for looking things up.
function logRemoved_(tab, cols, vals, by) {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sh = ss.getSheetByName("Removed");
  if (!sh) {
    sh = ss.insertSheet("Removed");
    sh.getRange("A:Z").setNumberFormat("@");
    sh.appendRow(["removed", "by", "tab", "item or unit", "sold for", "asking", "where", "status", "date sold", "link", "whole row"]);
    sh.setFrozenRows(1);
  }
  const o = {};
  cols.forEach((c, k) => { if (c) o[c] = vals[k] instanceof Date ? vals[k].toISOString() : String(vals[k] ?? ""); });
  sh.appendRow([Utilities.formatDate(new Date(), Session.getScriptTimeZone(), "yyyy-MM-dd h:mm a"), String(by || ""), tab, o.item || o.facility || "", o.price || o.paid || "",
                o.ask || "", o.where || o.city || "", o.status || "", o.date || o.bought || "", o.link || "", JSON.stringify(o)]);
}

function logRows_(name) {
  const sh = logSheet_(name), cols = logHead_(sh), tz = Session.getScriptTimeZone();
  return sh.getDataRange().getValues().slice(1).filter(r => r[0]).map(r => {
    const o = {};
    cols.forEach((c, i) => {
      if (!c) return;
      const v = r[i];
      o[c] = v instanceof Date ? Utilities.formatDate(v, tz, c === "start" || c === "end" ? "HH:mm" : "yyyy-MM-dd") : String(v ?? "");
    });
    return o;
  });
}

function logWrite_(b) {
  if (!LOG_COLS[b.sheet]) return {ok: false};
  const lock = LockService.getScriptLock();
  lock.waitLock(10000);
  try {
    const sh = logSheet_(b.sheet);
    const cols = logHead_(sh);
    if (b.action === "logsave") {
      const extra = Object.keys(b.row || {}).filter(k => /^[a-z]\w{0,30}$/.test(k) && cols.indexOf(k) < 0);
      if (extra.length) {
        sh.getRange(1, cols.length + 1, sh.getMaxRows(), extra.length).setNumberFormat("@");
        sh.getRange(1, cols.length + 1, 1, extra.length).setValues([extra]);
        cols.push(...extra);
      }
    }
    const last = sh.getLastRow();
    const ids = last > 0 ? sh.getRange(1, 1, last, 1).getValues().map(r => String(r[0])) : [];
    const i = ids.indexOf(String(b.row && b.row.id || b.id));
    if (b.action === "logdel") {
      // Removed rows are copied to the "Removed" tab first, so nothing is ever lost for good.
      if (i > 0) { logRemoved_(b.sheet, cols, sh.getRange(i + 1, 1, 1, cols.length).getValues()[0], b.by); sh.deleteRow(i + 1); }
      if (b.sheet === "Units") {  // a unit's sales go with it
        const s = logSheet_("Sales"), sl = s.getLastRow(), scols = logHead_(s);
        const units = sl > 0 ? s.getRange(1, 2, sl, 1).getValues().map(r => String(r[0])) : [];
        for (let j = units.length - 1; j > 0; j--) if (units[j] === String(b.id)) {
          logRemoved_("Sales", scols, s.getRange(j + 1, 1, 1, scols.length).getValues()[0], b.by);
          s.deleteRow(j + 1);
        }
      }
      return {ok: true};
    }
    const row = cols.map(c => c === "by" ? String(b.by || "") : c === "at" ? new Date().toISOString() : String(b.row[c] ?? ""));
    if (i > 0) sh.getRange(i + 1, 1, 1, cols.length).setValues([row]);
    else sh.appendRow(row);
    return {ok: true};
  } finally {
    lock.releaseLock();
  }
}

/**
 * Hourly kick for the bid updates (GitHub's own schedule is unreliable for this repo).
 * Setup: add a Script property GH_TOKEN (Project Settings -> Script properties) holding a
 * fine-grained GitHub token for this repo only, with "Actions: Read and write".
 * Then Triggers (alarm-clock icon) -> Add Trigger -> kickUpdate, Time-driven, Hour timer, Every hour.
 */
function kickUpdate() {
  const hour = Number(Utilities.formatDate(new Date(), "America/Los_Angeles", "H"));
  if (hour < 6 || hour > 22) return;  // 6 AM to 10 PM Pacific
  const token = PropertiesService.getScriptProperties().getProperty("GH_TOKEN");
  if (!token) throw new Error("Add the GH_TOKEN script property first.");
  const res = UrlFetchApp.fetch(
    "https://api.github.com/repos/ad204774/storage-auction-tracker/actions/workflows/daily.yml/dispatches", {
      method: "post",
      contentType: "application/json",
      headers: {Authorization: "Bearer " + token, Accept: "application/vnd.github+json"},
      payload: JSON.stringify({ref: "main", inputs: {email: hour === 6 ? "yes" : "no"}}),
      muteHttpExceptions: true,
    });
  if (res.getResponseCode() !== 204) throw new Error("GitHub said " + res.getResponseCode() + ": " + res.getContentText());
}
