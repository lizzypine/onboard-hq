"""Accessible page shell; all provider/checklist data comes from the API."""

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Onboard HQ</title>
  <link rel="icon" type="image/svg+xml" href="/static/favicon.svg?v=plumeria-1">
  <link rel="stylesheet" href="/static/provider-wizard.css?v=4">
  <style>
    * { box-sizing: border-box; }
    body { font-family: system-ui, sans-serif; margin: 0; background: #f4f6f8;
      color: #172b3a; line-height: 1.5; }
    main { max-width: 1000px; margin: auto; padding: 24px; }
    body[data-demo-role="manager"] { background: #fff6e5; }
    .manager-mode { display: inline-block; margin-left: 12px; padding: 5px 10px; border-radius: 5px; background: #ffedc2; color: #624600; font-weight: 600; }
    .manager-mode[hidden] { display: none; }
    section { background: white; border: 1px solid #cbd5df; border-radius: 8px;
      padding: 20px; margin: 20px 0; }
    h1, h2, h3, h4 { line-height: 1.25; }
    .app-overview { max-width: 76ch; font-size: 1.2rem; }
    .startup-notice { margin: 20px 0; padding: 16px 18px; border: 1px solid #bfd8e8;
      border-left: 5px solid #2a77a0; border-radius: 8px; background: #eef6ff; color: #174e78; }
    .startup-notice p { margin: 0; }
    .startup-notice p + p { margin-top: 6px; }
    .startup-notice-title { font-size: 1.05rem; font-weight: 700; }
    h2 { font-size: 1.25rem; margin-top: 0; }
    .section-heading { display: flex; justify-content: space-between;
      align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 16px; }
    .section-heading h2 { margin-bottom: 0; }
    .section-heading button { margin-left: auto; }
    h3 { font-size: 1.1rem; }
    h4 { margin: 0 0 12px; }
    label { display: block; font-weight: 600; margin-bottom: 6px; }
    input, select, textarea, button { font: inherit; padding: 9px; max-width: 100%; }
    select, textarea, input[type="text"], input[type="date"] { width: 100%; }
    textarea { min-height: 110px; resize: vertical; }
    button { cursor: pointer; border: 1px solid #788f9b; border-radius: 5px;
      color: #172b3a; background: #f1f6f8; }
    button.primary { color: white; background: #205f79; border-color: #205f79; }
    button.review-approve { color: white; background: #237344; border-color: #237344; }
    button.review-correct { color: #184c2b; background: #d6f0de; border-color: #72977d; }
    button.review-reject { color: white; background: #b4232f; border-color: #b4232f; }
    button:disabled { cursor: default; opacity: .6; }
    :focus-visible { outline: 3px solid #3088ac; outline-offset: 3px; }
    .date-help { display: inline-flex; align-items: center; justify-content: center;
      width: 21px; height: 21px; padding: 0; border-radius: 50%; font-size: 12px;
      background: white; color: #205f79; vertical-align: middle; flex: none; }
    .date-field-heading { display: flex; align-items: center; gap: 6px; margin-bottom: 6px; }
    .date-field-heading label { margin: 0; }
    .date-explanation { position: fixed; inset: auto; margin: 0; padding: 14px;
      width: min(300px, calc(100vw - 24px)); border: 1px solid #8da9b6;
      border-radius: 8px; background: white; color: #172b3a; font-size: 14px;
      line-height: 1.5; box-shadow: 0 5px 24px #172b3a33; }
    .actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
    .table-scroll { max-width: 100%; overflow-x: auto; }
    table { border-collapse: collapse; width: 100%; min-width: 540px; }
    th, td { text-align: left; padding: 10px 8px; border-bottom: 1px solid #dde5e9; }
    table[aria-label="Onboarding checklist"] { min-width: 760px; }
    table[aria-label="Onboarding checklist"] thead { background: #205B73; color: white; }
    .requirement-row td { border-bottom-color: #bdcfd9; vertical-align: top; }
    .requirement-row.stripe-odd { background: #FFFFFF; }
    .requirement-row.stripe-even { background: #F5F5F5; }
    .requirement-row.editing { box-shadow: inset 4px 0 #205B73; }
    .requirement-row.editing > td, .requirement-editor > td { background: #C5E0EF; }
    .editing-label { display: block; font-weight: 600; color: #205B73; }
    .status-badge { display: inline-block; padding: 3px 10px; border-radius: 999px;
      font-weight: 600; max-width: 240px; overflow-wrap: anywhere; }
    .status-badge:not(.status-unknown) { white-space: nowrap; }
    .status-finished { background: #ddf3e6; color: #185b36; }
    .status-progress { background: #dceefa; color: #174e78; }
    .status-attention { background: #fff0cc; color: #765000; }
    .status-unknown { background: #e9edf0; color: #354c5a; }
    #checklist-status:empty { display: none; }
    #pending-suggestions { color: #425d6b; }
    .requirement-suggestions > td { padding: 16px; background: #f4f8fb;
      border-left: 4px solid #ad7513; }
    .requirement-suggestions h3 { margin-top: 0; }
    p, li, blockquote { overflow-wrap: anywhere; }
    blockquote { margin: 12px 0; padding: 10px 14px; border-left: 3px solid #a9bfca;
      background: #f5f8fa; white-space: pre-wrap; }
    .suggestion { border-top: 1px solid #cbd5df; padding: 18px 0; }
    .update { padding-bottom: 16px; border-bottom: 2px solid #dce5ea; }
    .review-fields { border: 1px solid #cbd5df; background: #f5f8fa;
      border-radius: 6px; padding: 14px; margin-top: 14px; min-width: 0; }
    .review-table { min-width: 620px; table-layout: fixed; }
    .review-table th:nth-child(1) { width: 23%; }
    .review-table th:nth-child(2) { width: 29%; }
    .review-table th:nth-child(3) { width: 30%; }
    .review-table th:nth-child(4) { width: 18%; }
    .review-table td { vertical-align: top; overflow-wrap: anywhere; }
    .review-table .review-change { background: #fff2cc; box-shadow: inset 0 3px #ad7513; }
    .review-saved, .review-original, .review-change-label { display: block; font-size: .85rem; }
    .review-saved { color: #425d6b; margin-bottom: 8px; }
    .review-original { color: #425d6b; margin-top: 5px; }
    .review-change-label { font-weight: 600; margin-top: 7px; }
    .review-invalid .review-change-label { color: #8b2e23; }
    .confirmation { display: flex; gap: 8px; align-items: center; margin-top: 14px; }
    .notice { color: #425d6b; }
    #provider-creation-status:empty { display: none; }
    .monitoring-counts { display: grid; grid-template-columns: repeat(4, 1fr);
      gap: 12px; margin: 16px 0; }
    .monitoring-counts div { background: #f1f6f8; border: 1px solid #dce5ea;
      border-radius: 6px; padding: 12px; }
    .monitoring-counts dt { color: #425d6b; }
    .monitoring-counts dd { font-size: 1.6rem; font-weight: 700; margin: 4px 0 0; }
    .indicator { font-weight: 600; }
    .indicator.finished { color: #236044; }
    .indicator.overdue, .indicator.needs_review { color: #82401a; }
    #request-status { min-height: 1.5em; }
    @media (max-width: 600px) {
      main { padding: 14px; } section { padding: 16px; }
      .monitoring-counts { grid-template-columns: repeat(2, 1fr); }
    }
  </style>
  <link rel="stylesheet" href="/static/knowledge.css?v=4">
  <link rel="stylesheet" href="/static/checklist-editor.css?v=2">
  <link rel="stylesheet" href="/static/history.css?v=9">
  <link rel="stylesheet" href="/static/checklist-mobile.css?v=1">
  <link rel="stylesheet" href="/static/auth.css?v=2">
  <link rel="stylesheet" href="/static/brand.css">
  <link rel="stylesheet" href="/static/dashboard.css">
  <link rel="stylesheet" href="/static/selects.css?v=1">
  <style>body[data-session-pending] > main, body[data-session-pending] > .app-chrome { visibility: hidden; }</style>
  <script src="/static/onboarding.js?v=24" type="module"></script>
</head>
<body data-demo-role="manager" data-session-pending>
<p id="session-loading" role="status">Checking session… The first load may take a moment.</p>
<div class="app-chrome">
  <aside id="demo-session-banner" class="demo-banner" hidden>You are in demo mode. Logging out will remove any changes made during this session.</aside>
  <header class="app-header"><div class="app-header-inner">
    <div class="brand"><svg class="brand-mark" viewBox="0 0 48 48" aria-hidden="true"><path fill="currentColor" d="M3 24l7-7 12 12L41 9l7 7-26 27z"/></svg>Onboard HQ</div>
    <div class="account-session"><span id="account-kind"></span><button id="log-out" type="button" hidden>Log out</button></div>
  </div></header>
  <div class="app-hero"><div class="hero-inner"><h1>Provider onboarding</h1></div>
    <img class="hero-art" src="/static/onboarding-landscape.png" alt="">
  </div>
</div>
<main>
  <p class="app-overview"><strong>How it works:</strong> Track each newly hired provider's requirements,
    progress, deadlines, and proposed start date in one place. Turn administrative updates into
    suggested checklist changes for Manager review, and ask AI about saved progress and licensing guidance.</p>
  <aside class="startup-notice" aria-labelledby="startup-notice-heading">
    <p id="startup-notice-heading" class="startup-notice-title">The first load may take a moment</p>
    <p>This prototype uses a free database that pauses when it’s not in use. After a break,
      loading may take a little longer while it wakes up. Please wait while the app loads.
      If you see <strong>“Saved data is unavailable,”</strong> select <strong>Refresh data</strong> to try again.</p>
  </aside>
  <p class="notice"><strong>Prototype mode:</strong> All providers are fictional. Only manager mode can save checklist changes.</p>
  <section aria-labelledby="role-heading">
    <h2 id="role-heading">Demo role</h2>
    <label for="demo-role">Simulated role</label>
    <select id="demo-role"><option value="proposer">Non-manager</option><option value="manager" selected>Manager</option></select><span id="manager-mode" class="manager-mode">Manager mode</span>
    <p class="notice">Anyone can propose an update. Manager mode can add providers, edit checklist
      statuses and dates, archive or restore providers, and approve, correct, or reject suggestions. This switch simulates a role; it does not verify identity.</p>
  </section>
  <section aria-labelledby="provider-heading">
    <div class="section-heading"><h2 id="provider-heading">1. Select a provider</h2>
      <button id="add-provider" type="button" hidden><span class="provider-plus" aria-hidden="true">+</span>Add provider</button></div>
    <label>Provider view <select id="provider-state"><option value="active">Active</option><option value="archived">Archived</option></select></label>
<label for="provider">Provider</label>
    <select id="provider" disabled><option>Loading providers…</option></select>
    <p id="provider-description"></p>
    <div class="actions">
      <button id="refresh-data" type="button">Refresh data</button>
      <button id="archive-provider" type="button" hidden>Archive provider</button>
      <button id="restore-provider" type="button" class="primary" hidden>Restore provider</button>
    </div>
    <p id="provider-lifecycle-status" role="status" aria-live="polite"></p>
    <dialog id="provider-dialog" aria-labelledby="provider-modal-title" aria-describedby="provider-modal-description">
      <form id="provider-form" aria-label="Add provider">
        <header class="provider-modal-header">
          <div class="provider-modal-top"><div>
            <h2 id="provider-modal-title">Add a provider</h2>
            <p id="provider-modal-description">Set up a fictional provider and their onboarding checklist.</p>
          </div><button type="button" id="close-provider" class="provider-close" aria-label="Close Add provider">×</button></div>
          <ol id="provider-progress" class="provider-steps" aria-label="Setup progress"></ol>
        </header>
        <div id="provider-scroll" tabindex="0" role="region" aria-label="Scrollable provider setup">
          <p id="provider-modal-status" role="status" aria-live="polite"></p>
          <button type="button" id="retry-provider-catalog" hidden>Retry loading requirements</button>
          <div id="provider-step-content"></div>
        </div>
        <footer class="provider-modal-footer">
          <button type="button" id="provider-back" class="provider-quiet">← Back</button>
          <div class="provider-footer-actions"><button type="button" id="cancel-provider" class="provider-quiet">Cancel</button>
            <button type="submit" id="save-provider" class="primary" disabled>Continue →</button></div>
        </footer>
      </form>
    </dialog>
    <p id="provider-creation-status" role="status" aria-live="polite"></p>
    <button type="button" id="discard-provider-recovery" hidden>Discard unreadable provider draft</button>
  </section>
  <section aria-labelledby="checklist-heading">
    <div class="section-heading">
      <h2 id="checklist-heading">2. Onboarding checklist</h2>
    </div>
    <p id="pending-suggestions" role="status" aria-live="polite" hidden></p>
    <div id="monitoring-summary" role="region" aria-label="Monitoring summary" hidden>
      <dl class="monitoring-counts">
        <div><dt>Finished</dt><dd aria-label="Finished" id="count-finished"></dd></div>
        <div><dt>Remaining</dt><dd aria-label="Remaining" id="count-remaining"></dd></div>
        <div><dt>Overdue</dt><dd aria-label="Overdue" id="count-overdue"></dd></div>
        <div><dt>Needs review</dt><dd aria-label="Needs review" id="count-needs_review"></dd></div>
      </dl>
      <p class="notice">Remaining includes uncertain items. Needs review means the saved
        status, requirement, or provider type has no recognized completion rule;
        it does not mean a suggestion is awaiting approval.</p>
    </div>
    <p id="empty-checklist" hidden>No checklist requirements are saved for this provider.</p>
    <div id="checklist-scroll" class="table-scroll" tabindex="0" role="region" aria-label="Scrollable checklist">
      <p class="checklist-mobile-help" data-date-help>Expected completion dates</p>
      <table id="onboarding-checklist" role="table" aria-label="Onboarding checklist">
        <thead role="rowgroup"><tr role="row">
          <th id="checklist-column-requirement" role="columnheader" scope="col">Requirement</th>
          <th id="checklist-column-status" role="columnheader" scope="col">Status</th>
          <th id="checklist-column-expected-date" role="columnheader" scope="col" data-date-help>Expected completion date</th>
          <th id="checklist-column-deadline" role="columnheader" scope="col">Deadline</th>
          <th id="checklist-column-monitoring" role="columnheader" scope="col">Monitoring</th>
        </tr></thead>
        <tbody id="requirements" role="rowgroup"></tbody>
      </table>
    </div>
    <p id="checklist-status" role="status" aria-live="polite"></p>
    <button type="button" id="retry-checklist" hidden>Retry checklist save</button>
  </section>
  <section aria-labelledby="update-heading">
    <h2 id="update-heading">3. Updates</h2>
    <p id="update-help">Enter free text about any part of this candidate's onboarding status. Items will be reviewed for updates.</p>
    <p id="update-example" class="notice"><strong>Example (fictional):</strong> “The offer letter was signed.
      Drug screening is scheduled for January 12, 2027. Insurance credentialing is still pending.”</p>
    <form id="update-form" action="/updates/analyze" method="post">
      <label for="update-text">Original update</label>
      <textarea id="update-text" required enterkeyhint="send" aria-describedby="update-help update-example update-keyboard-help" placeholder="Enter an onboarding update"></textarea>
      <p id="update-keyboard-help" class="notice">Press Return to analyze. Shift+Return adds a new line.</p>
      <div class="actions"><button class="primary" id="submit-update" type="submit" disabled>Analyze update</button></div>
    </form>
    <p id="request-status" role="status" aria-live="polite">Loading saved data…</p>
    <p id="review-recovery-status" role="status" aria-live="polite"></p>
    <div class="actions">
      <button type="button" id="retry-review" hidden>Retry retained Manager decision</button>
      <button type="button" id="dismiss-review" hidden>Dismiss retained decision</button>
    </div>
  </section>
  <dialog id="history-dialog" aria-labelledby="history-heading">
    <header>
      <div class="history-title"><h2 id="history-heading">Update history</h2>
        <button type="button" class="history-close" data-close-history aria-label="Close dialog">×</button></div>
      <p id="history-context"></p>
      <div class="history-filter">
        <div class="history-picker"><label for="history-requirement">Requirement</label>
          <select id="history-requirement"></select></div>
      </div>
    </header>
    <div class="history-body">
      <div id="history-current" class="requirement-readonly-grid" role="group" aria-label="Saved requirement values" hidden></div>
      <div class="history-edit-actions">
        <button type="button" id="edit-history" hidden>Edit</button>
        <button type="button" id="retry-history-edit" hidden>Retry checklist save</button>
      </div>
      <p id="history-edit-status" role="status" aria-live="polite"></p>
      <div id="history-editor"></div>
      <div class="history-comment-actions">
        <button type="button" id="add-history-comment" hidden>Add comment</button>
        <button type="button" id="retry-history-comment" hidden>Retry saved comment</button>
      </div>
      <p id="history-comment-status" role="status" aria-live="polite"></p>
      <div id="history-comment-editor"></div>
      <section id="history-section" aria-labelledby="history-section-heading">
        <h3 id="history-section-heading">Activity</h3>
        <h3 id="history-global-heading" hidden>Saved activity</h3>
        <p id="history-activity-help">Review saved changes, comments and update decisions.</p>
        <div id="history-activity-actions" class="history-activity-actions" role="group" aria-label="Activity views">
          <button id="toggle-requirement-activity" type="button" aria-expanded="false"
            aria-controls="history-disclosure" aria-describedby="history-activity-help" disabled>View requirement activity</button>
          <button id="open-history" type="button" disabled>View all activity</button>
        </div>
        <div id="history-disclosure" hidden>
          <div class="history-section-title"><button type="button" id="refresh-history">Refresh history</button></div>
          <p id="history-status" role="status" aria-live="polite"></p>
          <div id="history-entries"></div>
        </div>
      </section>
    </div>
    <footer><button type="button" data-close-history>Close</button></footer>
  </dialog>
  <section id="knowledge-sources" aria-labelledby="sources-heading" hidden>
    <details id="licensing-guidance">
    <summary><h2 id="sources-heading"><span aria-hidden="true">4. </span>Manage licensing guidance</h2></summary>
    <p class="knowledge-muted">Published guidance informs Ask AI responses.</p>
    <p id="source-view-mode" class="knowledge-muted"></p>
    <p id="source-catalog-status" class="knowledge-status" role="status"></p>
    <div id="source-catalog"></div>
    <div class="knowledge-actions">
      <button type="button" id="reload-sources" hidden>Reload sources</button>
      <button type="button" id="check-source-operation" hidden>Check source operation</button>
      <button type="button" id="dismiss-source-operation" hidden>Dismiss unconfirmed operation</button>
    </div>
    </details>
  </section>
  <div id="ask-launcher" class="ask-launcher">
    <button id="open-ask" class="primary ask-trigger" type="button" aria-haspopup="dialog" disabled>
      <svg viewBox="0 0 28 28" width="21" height="21" aria-hidden="true" focusable="false">
        <path fill="currentColor" d="M12 2l2.8 8.2L23 13l-8.2 2.8L12 24l-2.8-8.2L1 13l8.2-2.8zM23 1l1.1 3.9L28 6l-3.9 1.1L23 11l-1.1-3.9L18 6l3.9-1.1zM24 18l.8 2.2L27 21l-2.2.8L24 24l-.8-2.2L21 21l2.2-.8z"/>
      </svg>Ask AI
    </button>
    <button id="ask-help-button" class="ask-help-button" type="button" aria-label="About Ask AI"
      aria-expanded="false" aria-controls="ask-help" aria-describedby="ask-help-text">?</button>
    <div id="ask-help" class="ask-help" role="region" aria-label="About Ask AI" hidden>
      <p id="ask-help-text">Ask about licensing requirements or the selected provider's onboarding progress. Answers use approved licensing sources and saved records, cite their evidence, and do not change the checklist. People are named only when saved evidence identifies their role.</p>
      <button id="dismiss-ask-help" type="button" aria-label="Dismiss Ask AI explanation">Dismiss</button>
    </div>
  </div>
  <dialog id="ask-dialog" class="knowledge-dialog" aria-labelledby="ask-heading" aria-describedby="ask-description">
    <header class="knowledge-dialog-header">
      <h2 id="ask-heading">Ask AI</h2>
      <button type="button" class="knowledge-close" aria-label="Close Ask AI">×</button>
      <p id="ask-description" class="knowledge-muted">Answers from approved licensing sources and saved onboarding records. Answers do not change the checklist. Questions and answers clear from this window when it closes. When debugging telemetry is enabled, questions, evidence and responses are retained in Logfire. Use synthetic information only.</p>
    </header>
    <div class="knowledge-dialog-body">
      <p id="ask-scope" class="knowledge-context"></p>
      <form id="ask-form">
        <label for="ask-question">What would you like to know?</label>
        <textarea id="ask-question" maxlength="2000" rows="3" required autofocus enterkeyhint="send"
          aria-describedby="ask-keyboard-help"
          placeholder="Ask about onboarding progress or licensing requirements"></textarea>
        <p id="ask-keyboard-help" class="knowledge-muted">Press Return to ask. Shift+Return adds a new line.</p>
        <button id="ask-submit" class="primary" type="submit">Ask question</button>
        <div class="knowledge-examples" role="group" aria-label="Suggested questions">
          <button type="button">Where are we with this person's onboarding?</button>
          <button type="button">Is anyone holding up onboarding?</button>
          <button type="button">Which DEA forms are used?</button>
          <button type="button">How many CE credits does a dentist need each year?</button>
          <button type="button">Which requirements are overdue?</button>
          <button type="button">What do I need before applying for DEA?</button>
        </div>
      </form>
      <div class="ask-feedback">
        <span class="ask-spinner" aria-hidden="true" hidden></span>
        <p id="ask-status" class="knowledge-status" role="status" aria-live="polite"></p>
        <span class="ask-elapsed knowledge-muted" aria-hidden="true" hidden></span>
      </div>
      <div id="ask-answer" class="knowledge-answer" aria-live="polite" aria-busy="false"></div>
    </div>
  </dialog>
  <dialog id="source-dialog" class="knowledge-dialog" aria-labelledby="source-heading">
    <header class="knowledge-dialog-header">
      <h2 id="source-heading">Review licensing source</h2>
      <button type="button" class="knowledge-close" aria-label="Close source review">×</button>
      <p id="source-context" class="knowledge-muted"></p>
    </header>
    <div class="knowledge-dialog-body">
      <p id="source-editor-status" class="knowledge-status" role="status"></p>
      <div class="knowledge-actions">
        <button type="button" id="reload-source-version" hidden>Reload saved version</button>
        <button type="button" id="check-editor-operation" hidden>Check source operation</button>
        <button type="button" id="dismiss-editor-operation" hidden>Dismiss unconfirmed operation</button>
      </div>
      <div id="source-editor"></div>
    </div>
  </dialog>
</main>
</body>
</html>
"""
