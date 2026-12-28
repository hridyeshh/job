// Run: node apps_script/test_linkedin_alerts.mjs
// The emails below are real alerts with the greeting and link tokens removed.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const link = (id) => `View job: https://www.linkedin.com/comm/jobs/view/${id}/?trackingId=x&otpToken=SECRET`;
const LINE = '---------------------------------------------------------';

const DIGEST = `Hi there,
Motive is hiring for a Software Engineer (Backend) role. This is based on your alert for “Software Engineer”.

Manage alerts: https://www.linkedin.com/comm/jobs/alerts?x=1
Software Engineer (Backend)
Motive
Bengaluru

This company is actively hiring
${link(4480040032)}

${LINE}

System Software Engineer - Performance Verification Infrastructure
NVIDIA
Bengaluru

This company is actively hiring
${link(4464152532)}

${LINE}

Software Engineer (SRE)
Cisco
Bengaluru

4 connections
${link(4498548125)}

${LINE}

AI Engineer
Jitterbit
Bengaluru
Apply with resume & profile
${link(4341792656)}

${LINE}

Software Development Engineer II
JioStar
Greater Bengaluru Area

4 school alumni
${link(4446620359)}

${LINE}

See all jobs on LinkedIn: https://www.linkedin.com/comm/jobs/search-results/?x=1

New jobs from your other alerts

<strong class="font-bold">Software Engineer</strong> jobs in India

Software Engineer (Backend)
Motive
Bengaluru

This company is actively hiring
${link(4480040032)}

${LINE}

Software Engineer (Application Engineering) - Senior Member
D. E. Shaw India Private Limited
Hyderabad

This company is actively hiring
${link(4426380665)}
`;

const FRESHER = `Hi there,
mple.ai is hiring for a Founder's Associate role. This is based on your alert for “software engineer fresher”.
Founder's Associate
mple.ai
Mumbai
Apply with resume & profile
${link(4504210263)}

${LINE}

Software Engineer – Agentic AI & Full Stack
ComplySec360™ by ENGAIZ
Bengaluru
Apply with resume & profile
${link(4505220025)}

${LINE}

Talent Network for Freshers to Mid-Level Tech Professionals (Future Roles)
Versatile Club Employer of Record
India

This company is actively hiring
${link(4504981627)}
`;

const SUGGESTIONS = `Expand your search

Recommendations based on your activity.

Gaming jobs
https://www.linkedin.com/comm/jobs/search-results/?x=1

Software Developer
IBM
Hyderabad
${link(4499996449)}

${LINE}

View all jobs: https://www.linkedin.com/comm/jobs/search-results/?x=1

Java jobs
https://www.linkedin.com/comm/jobs/search-results/?x=1

Java Backend Developer
Synechron
Gachibowli
${link(4463544586)}
`;

// --- Small stand-ins for Google's services ---
const HEADERS = ['Company', 'Role', 'POC name', 'POC title', 'POC email', 'Email check', 'POC LinkedIn',
  'Salary', 'Location', 'Posted', 'Applied?', 'Job link', 'Notes'];
const grid = [HEADERS, ['IBM', 'Software  developer', ...Array(11).fill('')]]; // already in the sheet
const props = {};
const logs = [];
const mail = (body, day) => ({ getPlainBody: () => body.replace(/\n/g, '\r\n'), getDate: () => new Date(`2026-12-${day}T06:00:00Z`) });
const sheet = {
  getDataRange: () => ({ getValues: () => grid.map((r) => [...r]) }),
  getLastRow: () => grid.length,
  getRange: (row, col) => ({
    copyTo() {},
    setValues: (rows) => grid.push(...rows),
    setValue: (value) => { grid[row - 1][col - 1] = value; },
  }),
  getRowHeight: () => 42,
  setRowHeight() {},
};
// Hunter's answers, by company. Anything else is a miss.
const person = (first_name, position, status) => ({
  value: `${first_name.toLowerCase()}@example.com`, first_name, last_name: 'Test', position, position_raw: null,
  linkedin: `https://www.linkedin.com/in/${first_name.toLowerCase()}`, phone_number: null, verification: { status },
});
const HUNTER = {
  Motive: { domain: 'motive.com', organization: 'Motive', emails: [person('Asha', 'HR Director', 'valid'), person('Ravi', 'Talent Acquisition', 'valid')] },
  Jitterbit: { domain: 'other.com', organization: 'Another Firm', emails: [person('Wrong', 'Recruiter', 'valid')] },
  Synechron: { domain: 'synechron.com', organization: 'Synechron', emails: [person('Meera', 'HR Manager', 'accept_all')] },
};
const asked = [];
const scriptProps = {};
let hunterStatus = 200;
const ctx = vm.createContext({
  console: { log: (m) => logs.push(m), warn: (m) => logs.push(m) },
  UrlFetchApp: {
    fetch: (url) => {
      const company = new URL(url).searchParams.get('company');
      asked.push(company);
      const data = HUNTER[company] ?? { domain: null, organization: null, emails: [] };
      return { getResponseCode: () => hunterStatus, getContentText: () => JSON.stringify({ data }) };
    },
  },
  SpreadsheetApp: { getActive: () => ({ getSheetByName: () => sheet }), CopyPasteType: {} },
  PropertiesService: {
    getDocumentProperties: () => ({ getKeys: () => Object.keys(props), setProperties: (p) => Object.assign(props, p) }),
    getScriptProperties: () => ({ getProperty: (name) => scriptProps[name] ?? null }),
  },
  GmailApp: { search: () => [], getMessagesForThreads: () => [[mail(FRESHER, 25)], [mail(DIGEST, 27)], [mail(SUGGESTIONS, 24)]] },
  Utilities: { formatDate: (d) => `${d.getUTCDate()} Dec 2026` },
});
vm.runInContext(readFileSync(new URL('./linkedin_alerts.gs', import.meta.url), 'utf8'), ctx);

// Parsing: every listing is read, including ones after headings and greetings
const digest = ctx.parseJobs(DIGEST);
assert.equal(digest.jobs.length, 7);
assert.equal(digest.unreadable, 0);
assert.deepEqual({ ...digest.jobs[0] }, { id: '4480040032', title: 'Software Engineer (Backend)', company: 'Motive', location: 'Bengaluru' });
assert.equal(ctx.parseJobs(FRESHER).jobs[0].title, "Founder's Associate");
assert.equal(ctx.parseJobs(SUGGESTIONS).jobs[1].company, 'Synechron');
assert.equal(ctx.parseJobs(`Only a title\n${link(1)}`).unreadable, 1);

// Matching, on titles seen in the inbox
const match = (title, location = 'Bengaluru') => ctx.isMatch({ title, location });
for (const t of ['Golang Developer', 'Backend Engineer (SDE II) - India', 'Member of Technical Staff, Backend',
  'Full stack 243', 'Web Solutions Engineer I, YouTube', 'SDE-1', 'Full Stack Engineer, WhatsApp', 'Software Engineer II']) {
  assert.ok(match(t), `should match: ${t}`);
}
for (const t of ['Staff Software Engineer', 'Software Development Engineer 3', 'Software Engineer (3-5)',
  'Software Engineer, Backend  (3-5 years)', 'Full Stack Engineer (Technical Leadership), WhatsApp', 'Senior Backend Engineer',
  'Software Engineer III', 'Software Engineer Intern', "Founder's Associate"]) {
  assert.ok(!match(t), `should not match: ${t}`);
}
assert.ok(!match('Software Engineer', 'Mumbai'));
assert.ok(match('Software Engineer', 'India'));

// Full run: closest titles first, then newest
ctx.importLinkedInJobs();
const added = grid.slice(2);
assert.deepEqual(added.map((r) => r[0]), ['Motive', 'Jitterbit', 'ComplySec360™ by ENGAIZ', 'Synechron', 'JioStar']);
assert.equal(added[0][11], '=HYPERLINK("https://www.linkedin.com/jobs/view/4480040032/","Open job")');
assert.equal(added[0][10], 'Not applied');
assert.match(added[4][12], /Level II/);
assert.ok(!JSON.stringify(grid).includes('SECRET'), 'login tokens must stay out of the sheet');

// Without a Hunter key, rows still get a city, a date and a recruiter search
const col = (row, name) => row[HEADERS.indexOf(name)];
assert.equal(asked.length, 0);
assert.equal(col(added[0], 'Location'), 'Bangalore');
assert.equal(col(added[3], 'Location'), 'Hyderabad');
assert.equal(col(added[0], 'Posted'), 'By 27 Dec 2026');
assert.match(col(added[0], 'POC LinkedIn'), /keywords=Motive%20recruiter%20India","Find recruiter"/);
assert.ok(!grid[1].some((v) => /recruiter/.test(v)), 'rows that did not come from alerts are left alone');

// Out of credits: rows stay marked as not looked up
scriptProps.HUNTER_API_KEY = 'test';
hunterStatus = 429;
ctx.importLinkedInJobs();
assert.equal(asked.length, 1);
assert.equal(col(added[0], 'Email check'), '-');

// With credits: recruiters win over other HR, and another firm's contact is refused
hunterStatus = 200;
ctx.importLinkedInJobs();
assert.equal(col(added[0], 'POC name'), 'Ravi Test');
assert.equal(col(added[0], 'Email check'), 'Verified');
assert.match(col(added[0], 'POC LinkedIn'), /in\/ravi","Open profile"/);
assert.match(col(added[0], 'Notes'), /from motive\.com/);
assert.equal(col(added[1], 'POC name'), '');
assert.equal(col(added[1], 'Email check'), 'Not found');
assert.equal(col(added[3], 'Email check'), 'Unverified');

// Nobody is looked up twice
const before = asked.length;
ctx.importLinkedInJobs();
assert.equal(asked.length, before);

// The duplicate that got into the real sheet
assert.equal(ctx.jobKey('Purplle', 'SDE I, Fullstack'), ctx.jobKey('Purplle.com', 'Software Development Engineer I- Fullstack'));
assert.notEqual(ctx.jobKey('Amazon', 'SDE I'), ctx.jobKey('Amazon', 'SDE II'));

// A second run adds nothing, even for a row the user deleted
grid.pop();
ctx.importLinkedInJobs();
assert.equal(grid.length, 6);

// Email text cannot become a formula
assert.equal(ctx.plain('=IMPORTXML("x")'), '\'=IMPORTXML("x")');

console.log(logs.join('\n'));
console.log('All checks passed');
