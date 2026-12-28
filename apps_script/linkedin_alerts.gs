/**
 * Reads LinkedIn job alert emails from your Gmail and adds matching jobs to the
 * "Applications" tab of this sheet. It never opens linkedin.com.
 *
 * Install: in the sheet, open Extensions > Apps Script, paste this file, save,
 * choose "setup" in the toolbar and press Run. It imports once, then every
 * morning between 8 and 9 on Google's servers.
 */

const TAB = 'Applications';
const QUERY = 'from:(jobalerts-noreply@linkedin.com OR jobs-noreply@linkedin.com) newer_than:14d';
const MAX_PER_RUN = 25; // the rest wait for the next run

// Contacts come from Hunter: 1 credit per company found, misses are free, 50 credits a month.
// Add your key under Project Settings > Script properties, as HUNTER_API_KEY.
const CONTACTS_PER_RUN = 5;
const ALERT_NOTE = /^LinkedIn alert, (\d+ \w+ \d+)/;

// Edit these to change what counts as a match. Alerts only give title, company and city.
const CITIES = /bengaluru|bangalore|pune|hyderabad|gachibowli|gurgaon|gurugram|delhi|noida|remote|^india$/i;
const ROLES = /software|developer|full[\s-]?stack|back[\s-]?end|\bsde|\bswe\b|golang|typescript|\bnode|\breact|\bweb\b|\bai engineer|product engineer|founding engineer|technical staff|forward deployed/i;
const TOO_SENIOR = /\bsenior\b|\bsr\b|(?<!technical )\bstaff\b|principal|\blead(ership)?\b|architect|manager|director|\bhead\b|\bI(II|V)\b|\b(engineer|developer|sde|level|l)[\s-]*[3-9]\b|\b([3-9]|1\d)\s*(\+|-|–|to\b)/i;
const OTHER_FIELD = /\bintern(ship)?\b|\bsdet\b|\bqa\b|\btest|\bsre\b|devops|embedded|firmware|system software|\.net\b|\bphp\b|salesforce|\bsap\b|talent network/i;
// Titles closest to the resume. These go to the top of each day's batch.
const STRONG = /golang|\bgo\b|full[\s-]?stack|back[\s-]?end|typescript|\bnode|\breact|next\.?js|agentic|\bllm\b|\bai engineer/i;
const LEVEL_TWO = /\bII\b|\b(engineer|developer|sde)[\s-]*2\b/i;

function setup() {
  ScriptApp.getProjectTriggers()
    .filter((t) => t.getHandlerFunction() === 'importLinkedInJobs')
    .forEach((t) => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('importLinkedInJobs')
    .timeBased().everyDays(1).atHour(8).inTimezone('Asia/Kolkata').create();
  importLinkedInJobs();
}

function importLinkedInJobs() {
  const sheet = SpreadsheetApp.getActive().getSheetByName(TAB);
  if (!sheet) throw new Error(`No tab named "${TAB}"`);
  const [headers, ...rows] = sheet.getDataRange().getValues();
  const companyCol = headers.indexOf('Company');
  const roleCol = headers.indexOf('Role');
  if (companyCol < 0 || roleCol < 0) throw new Error('Row 1 needs "Company" and "Role" headers');

  // Added job IDs are remembered, so a row you delete does not come back.
  const store = PropertiesService.getDocumentProperties();
  const seen = new Set(store.getKeys());
  const inSheet = new Set(rows.map((r) => jobKey(r[companyCol], r[roleCol])));

  const messages = GmailApp.getMessagesForThreads(GmailApp.search(QUERY, 0, 200)).flat()
    .sort((a, b) => b.getDate() - a.getDate());

  const found = [];
  let read = 0;
  let unreadable = 0;
  for (const message of messages) {
    const parsed = parseJobs(message.getPlainBody());
    read += parsed.jobs.length;
    unreadable += parsed.unreadable;
    for (const job of parsed.jobs) {
      const key = jobKey(job.company, job.title);
      if (!isMatch(job) || seen.has(job.id) || inSheet.has(key)) continue;
      seen.add(job.id);
      inSheet.add(key);
      found.push({ ...job, date: message.getDate() });
    }
  }

  // Closest titles first. The sort is stable, so newer alerts stay ahead within each group.
  found.sort((a, b) => STRONG.test(b.title) - STRONG.test(a.title));
  const picked = found.slice(0, MAX_PER_RUN);

  if (picked.length) {
    const last = sheet.getLastRow();
    const target = sheet.getRange(last + 1, 1, picked.length, headers.length);
    if (rows.length) {
      const style = sheet.getRange(last, 1, 1, headers.length);
      style.copyTo(target, SpreadsheetApp.CopyPasteType.PASTE_FORMAT, false);
      style.copyTo(target, SpreadsheetApp.CopyPasteType.PASTE_DATA_VALIDATION, false);
    }
    target.setValues(picked.map((job) => toRow(job, headers)));
    store.setProperties(Object.fromEntries(picked.map((job) => [job.id, '1'])));
  }

  console.log(`${messages.length} emails, ${read} listings read, ${picked.length} added, `
    + `${found.length - picked.length} waiting for the next run, ${unreadable} could not be read`);
  finishAlertRows(sheet);
}

/** Fills in what the emails leave out. Writes single cells, so your edits and links stay. */
function finishAlertRows(sheet) {
  const [headers, ...rows] = sheet.getDataRange().getValues();
  const alerts = rows.map((values, i) => ({
    row: i + 2,
    get: (name) => values[headers.indexOf(name)],
    set: (name, value) => {
      const c = headers.indexOf(name);
      if (c >= 0) sheet.getRange(i + 2, c + 1).setValue(value);
    },
  })).filter((r) => ALERT_NOTE.test(r.get('Notes')));
  const alertDate = (r) => r.get('Notes').match(ALERT_NOTE)[1];

  for (const r of alerts.filter((a) => a.get('Posted') === 'Not shown')) {
    r.set('Location', city(r.get('Location')));
    r.set('Posted', `By ${alertDate(r)}`); // it was already open when the alert arrived
    if (!r.get('POC LinkedIn')) {
      const search = encodeURIComponent(`${companyName(r.get('Company'))} recruiter India`);
      r.set('POC LinkedIn', `=HYPERLINK("https://www.linkedin.com/search/results/people/?keywords=${search}","Find recruiter")`);
    }
    sheet.setRowHeight(r.row, sheet.getRowHeight(2));
  }

  const key = PropertiesService.getScriptProperties().getProperty('HUNTER_API_KEY');
  if (!key) {
    console.warn('No HUNTER_API_KEY in Script properties, so no contacts were looked up');
    return;
  }
  // "-" means not looked up yet. Newest alerts first.
  const waiting = alerts
    .filter((r) => r.get('Email check') === '-' && !r.get('POC name') && !r.get('POC email')
      && r.get('Applied?') === 'Not applied')
    .sort((a, b) => new Date(alertDate(b)) - new Date(alertDate(a)));
  let spent = 0;
  let filled = 0;
  for (const r of waiting) {
    if (spent >= CONTACTS_PER_RUN) break;
    const { error, charged, contact, domain } = findContact(companyName(r.get('Company')), key);
    if (error) {
      console.warn(`Hunter stopped: ${error}`);
      break;
    }
    if (charged) spent++;
    if (!contact) {
      r.set('Email check', 'Not found');
      continue;
    }
    const name = [contact.first_name, contact.last_name, contact.phone_number].filter(Boolean).join(' ');
    r.set('POC name', plain(name));
    r.set('POC title', plain(contact.position_raw || contact.position || ''));
    r.set('POC email', plain(contact.value));
    r.set('Email check', contact.verification?.status === 'valid' ? 'Verified' : 'Unverified');
    if (/^https:\/\/([a-z]+\.)?linkedin\.com\/[^"\s]+$/.test(contact.linkedin || '')) {
      r.set('POC LinkedIn', `=HYPERLINK("${contact.linkedin}","Open profile")`);
    }
    r.set('Notes', `${r.get('Notes')} Contact is from ${domain}, so check it is the right company.`);
    filled++;
  }
  console.log(`${filled} contacts added, ${spent} Hunter credits used`);
}

/** Looks for a recruiter first, then anyone in HR. */
function findContact(company, key) {
  const response = UrlFetchApp.fetch(
    `https://api.hunter.io/v2/domain-search?company=${encodeURIComponent(company)}&department=hr&type=personal&limit=10`,
    { headers: { 'X-API-KEY': key }, muteHttpExceptions: true },
  );
  const status = response.getResponseCode();
  if (status === 400) return {}; // a name Hunter cannot search
  if (status !== 200) return { error: `status ${status} (401 is a wrong key, 429 is no credits left)` };
  const { organization, domain, emails } = JSON.parse(response.getContentText()).data;
  const charged = emails.length > 0;
  const [wanted, got] = [words(company), words(organization)];
  if (!charged || !got || !(got.includes(wanted) || wanted.includes(got))) return { charged };
  const title = (e) => e.position_raw || e.position || '';
  const contact = emails.find((e) => /recruit|talent|hiring/i.test(title(e))) || emails[0];
  return { charged, contact, domain };
}

/** Uses the same city names as the rest of the sheet, so its filters work. */
function city(location) {
  const names = [[/bengaluru|bangalore/i, 'Bangalore'], [/gurugram|gurgaon/i, 'Gurgaon'],
    [/hyderabad|gachibowli/i, 'Hyderabad'], [/pune/i, 'Pune'], [/noida/i, 'Noida'], [/delhi/i, 'New Delhi']];
  const match = names.find(([pattern]) => pattern.test(location));
  return match ? match[1] : location;
}

/** Each listing is a "title / company / city" paragraph followed by a "View job:" link. */
function parseJobs(text) {
  const jobs = [];
  let unreadable = 0;
  let block = [];
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    const link = line.match(/^View job:.*\/jobs\/view\/(\d+)/);
    if (link) {
      const paragraph = block.join('\n').split(/\n{2,}/)
        .map((p) => p.split('\n').filter(Boolean))
        .find((p) => p.length >= 3);
      if (paragraph) {
        const [title, company, location] = paragraph;
        jobs.push({ id: link[1], title, company, location });
      } else {
        unreadable++;
      }
    }
    // Links, divider lines and the greeting all end whatever came before them.
    if (/https?:\/\/|^-{5,}$|based on your alert for/.test(line)) block = [];
    else block.push(line);
  }
  return { jobs, unreadable };
}

function isMatch({ title, location }) {
  return CITIES.test(location) && ROLES.test(title)
    && !TOO_SENIOR.test(title) && !OTHER_FIELD.test(title);
}

function toRow(job, headers) {
  const notes = [`LinkedIn alert, ${Utilities.formatDate(job.date, 'Asia/Kolkata', 'd MMM yyyy')}.`];
  if (STRONG.test(job.title)) notes.push('Close title match.');
  if (LEVEL_TWO.test(job.title)) notes.push('Level II, so ask about level I.');
  notes.push('Check the experience it asks for.');
  const values = {
    'Company': plain(job.company.replace(/\.com$/i, '')), // or Sheets turns it into a link
    'Role': plain(job.title),
    'Email check': '-',
    'Salary': 'Not listed',
    'Location': plain(job.location),
    'Posted': 'Not shown',
    'Applied?': 'Not applied',
    // Rebuilt from the ID: links in the emails carry a login token.
    'Job link': `=HYPERLINK("https://www.linkedin.com/jobs/view/${job.id}/","Open job")`,
    'Notes': notes.join(' '),
  };
  return headers.map((h) => values[h] ?? '');
}

/** Email text must never run as a sheet formula. */
function plain(text) {
  return /^[=+\-@]/.test(text) ? `'${text}` : text;
}

/** "Purplle.com" and "Purplle" are one company, "SDE I" and "Software Development Engineer I" one role. */
function jobKey(company, role) {
  const title = words(role).replace(/software development engineer/g, 'sde').replace(/fullstack/g, 'full stack');
  return `${words(companyName(company))}|${title}`;
}

function companyName(company) {
  return String(company).replace(/\.com$/i, '').replace(/\s+(in india|(india )?(pvt\.?|private) (ltd\.?|limited))$/i, '');
}

function words(text) {
  return String(text ?? '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
}
