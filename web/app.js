const $ = (selector) => document.querySelector(selector);
const money = (value) => '฿' + Number(value).toLocaleString('en-US');
let conversation = sessionStorage.getItem('rentline-conversation') || crypto.randomUUID();
sessionStorage.setItem('rentline-conversation', conversation);
let staffToken = '';
let activeView = 'customer';
let busy = false;
const seenQuotes = new Map();
let retryEvent = null;
let businessDate = null;

function futureExampleDate() {
  const today = businessDate || new Date().toLocaleDateString('en-CA');
  const date = new Date(today + 'T12:00:00Z');
  date.setUTCDate(date.getUTCDate() + 7);
  return date.toISOString().slice(0, 10);
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function api(path, options = {}) {
  const response = await fetch(path, {cache: 'no-store', ...options});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Request failed. Please try again.');
  return data;
}

function toast(text) {
  $('#toast').textContent = text;
  $('#toast').hidden = false;
  setTimeout(() => { $('#toast').hidden = true; }, 4000);
}

function addMessage(text, role = 'assistant') {
  const row = element('div', undefined, `message ${role}`);
  if (role === 'assistant') row.append(element('div', '✳', 'message-icon'));
  const content = element('div');
  if (role === 'assistant') content.append(element('div', 'RENTLINE ASSISTANT', 'message-name'));
  content.append(element('div', text, 'bubble'));
  row.append(content);
  $('#messages').append(row);
  $('#messages').scrollTop = $('#messages').scrollHeight;
  return content;
}

function quoteCard(quote, parent) {
  const card = element('div', undefined, 'quote-card');
  card.append(element('h3', `${quote.id} · ${quote.qty} ${quote.type}(s)`));
  const details = element('dl');
  const rows = [
    ['Rental period', `${quote.start} → ${quote.end}`],
    ['Duration', `${quote.days} days (inclusive)`],
    ['Rental', money(quote.rental)],
    ['Discount', '−' + money(quote.discount)],
    ['Delivery', money(quote.delivery)],
    ['VAT · 7%', money(quote.vat)],
  ];
  for (const [label, value] of rows) details.append(element('dt', label), element('dd', value));
  card.append(details, element('div', money(quote.total), 'quote-total'));
  card.append(element('small', `Valid until ${new Date(quote.valid_until).toLocaleDateString()}. Availability checked; equipment is not reserved.`));
  parent.append(card);
  $('#messages').scrollTop = $('#messages').scrollHeight;
}

function showReplySource(parent, response) {
  const label = parent.querySelector('.message-name');
  if (!label) return;
  if (response.reply_source === 'ollama') label.textContent = `RENTLINE ASSISTANT · ${response.reply_model || 'LOCAL AI'}`;
  else if (response.reply_source === 'fallback') label.textContent = 'RENTLINE ASSISTANT · SAFE FALLBACK';
}

async function sendMessage(event) {
  event.preventDefault();
  const text = $('#message').value.trim();
  if (!text || busy) return;
  busy = true;
  $('#send').disabled = true;
  $('#message').disabled = true;
  $('#new-chat').disabled = true;
  const payload = retryEvent && retryEvent.text === text ? retryEvent : {
    event_id: crypto.randomUUID(), conversation_id: conversation, text,
    sender: {name: 'Demo customer', phone: '0800000000'}, ts: new Date().toISOString(),
  };
  retryEvent = payload;
  addMessage(text, 'user');
  const waiting = addMessage('Checking your request…');
  try {
    const result = await api('/webhook', {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
    });
    waiting.querySelector('.bubble').textContent = result.reply;
    showReplySource(waiting, result);
    if (result.quote) quoteCard(result.quote, waiting);
    if (result.quote_id) seenQuotes.set(result.quote_id, result.status);
    retryEvent = null;
    $('#message').value = '';
  } catch (error) {
    waiting.querySelector('.bubble').textContent = `${error.message} Send the same message again to safely retry.`;
  } finally {
    busy = false;
    $('#send').disabled = false;
    $('#message').disabled = false;
    $('#new-chat').disabled = false;
    $('#message').focus();
  }
}

async function pollCustomer() {
  if (busy) return;
  const cid = conversation;
  try {
    const data = await api('/api/quotes?conversation_id=' + encodeURIComponent(cid));
    if (conversation !== cid || busy) return;
    for (const quote of data.quotes) {
      if (seenQuotes.get(quote.id) === quote.status) continue;
      seenQuotes.set(quote.id, quote.status);
      if (quote.status === 'sent') {
        const parent = addMessage(quote.reply || `Your quotation ${quote.id} is ready.`);
        showReplySource(parent, quote);
        quoteCard(quote, parent);
      } else if (quote.status === 'rejected') {
        const parent = addMessage(quote.reply || `Our team could not approve request ${quote.id}. Please contact the rental team or try different rental details.`);
        showReplySource(parent, quote);
      } else {
        const parent = addMessage(quote.reply || `Request ${quote.id} is awaiting staff approval. Your quote will appear here when approved.`);
        showReplySource(parent, quote);
      }
    }
  } catch (_) { /* Keep existing conversation visible during a disconnect. */ }
}

async function loadDashboard() {
  if (!staffToken) return;
  try {
    const data = await api('/api/dashboard', {headers: {Authorization: 'Bearer ' + staffToken}});
    $('#staff-error').textContent = '';
    $('#staff-login').hidden = true;
    $('#staff-content').hidden = false;
    $('#request-count').textContent = data.requests;
    $('#pending-count').textContent = data.quotes.filter(q => q.status === 'pending').length;
    $('#sent-count').textContent = data.quotes.filter(q => q.status === 'sent').length;
    $('#quote-rows').replaceChildren();
    $('#empty-quotes').hidden = data.quotes.length !== 0;
    for (const quote of data.quotes) {
      const row = element('tr');
      const reference = element('td', quote.id);
      reference.append(element('small', `${quote.qty} × ${quote.type}`));
      const dates = element('td', quote.start + ' → ' + quote.end);
      dates.append(element('small', `${quote.days} days · ${quote.needs_approval ? 'Staff review required' : 'Within standard limits'}`));
      const price = element('td', money(quote.total));
      price.append(element('small', `Discount ${money(quote.discount)} · VAT ${money(quote.vat)}`));
      const status = element('td');
      status.append(element('span', {sent: 'Sent', pending: 'Awaiting review', rejected: 'Rejected'}[quote.status], `pill ${quote.status}`));
      const review = element('td');
      if (quote.status === 'pending') {
        const actions = element('div', undefined, 'review-actions');
        for (const decision of ['approve', 'reject']) {
          const button = element('button', decision === 'approve' ? 'Approve ↗' : 'Reject');
          button.addEventListener('click', async () => {
            for (const child of actions.children) child.disabled = true;
            try {
              await api('/api/decision', {method: 'POST', headers: {'Content-Type': 'application/json', Authorization: 'Bearer ' + staffToken}, body: JSON.stringify({quote_id: quote.id, decision})});
              toast(decision === 'approve' ? 'Approved. The quotation is now available to the customer.' : 'Request rejected. Customer status updated.');
              await loadDashboard();
              await pollCustomer();
            } catch (error) {
              $('#staff-error').textContent = error.message;
              for (const child of actions.children) child.disabled = false;
            }
          });
          actions.append(button);
        }
        review.append(actions);
      } else review.textContent = '—';
      row.append(reference, dates, price, status, review);
      $('#quote-rows').append(row);
    }
    $('#audit-list').replaceChildren();
    for (const entry of data.audit) {
      const row = element('div', undefined, 'audit-row');
      row.append(element('span', undefined, 'dot'), element('span', entry.action.replaceAll('_', ' ')), element('code', entry.reference), element('time', entry.created_at + ' UTC'));
      $('#audit-list').append(row);
    }
    if (!data.audit.length) $('#audit-list').append(element('div', 'Your workflow activity will appear here.', 'empty'));
  } catch (error) {
    $('#staff-error').textContent = error.message;
  }
}

for (const button of document.querySelectorAll('[data-view]')) {
  button.addEventListener('click', () => {
    activeView = button.dataset.view;
    for (const item of document.querySelectorAll('[data-view]')) item.classList.toggle('active', item === button);
    $('#customer-view').hidden = activeView !== 'customer';
    $('#staff-view').hidden = activeView !== 'staff';
    $('#breadcrumb').textContent = activeView === 'customer' ? 'Rental assistant' : 'Staff workspace';
    if (activeView === 'staff') loadDashboard();
    else pollCustomer();
  });
}
for (const button of document.querySelectorAll('[data-prompt]')) {
  button.addEventListener('click', () => { $('#message').value = button.dataset.prompt.replace('{start}', futureExampleDate()); $('#message').focus(); });
}
$('#chat-form').addEventListener('submit', sendMessage);
$('#message').addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); $('#chat-form').requestSubmit(); }
});
$('#new-chat').addEventListener('click', () => {
  conversation = crypto.randomUUID();
  sessionStorage.setItem('rentline-conversation', conversation);
  retryEvent = null;
  seenQuotes.clear();
  $('#messages').replaceChildren();
  addMessage('A fresh start. What equipment do you need, and what are your rental dates?');
  $('#message').value = '';
  $('#message').focus();
});
$('#staff-login').addEventListener('submit', event => {
  event.preventDefault(); staffToken = $('#staff-token').value.trim(); $('#staff-token').value = ''; loadDashboard();
});
$('#refresh').addEventListener('click', loadDashboard);
api('/api/config').then(config => {
  businessDate = config.today;
  $('#model-label').textContent = `${config.provider === 'ollama' ? 'Local model' : 'Model'} · ${config.model}`;
  $('#message').placeholder = `e.g. 2 forklifts starting ${futureExampleDate()} for 10 days`;
}).catch(() => {});
pollCustomer();
setInterval(() => { pollCustomer(); if (activeView === 'staff' && staffToken) loadDashboard(); }, 5000);
