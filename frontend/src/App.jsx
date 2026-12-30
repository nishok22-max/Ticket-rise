import { useEffect, useRef, useState } from 'react';

const queues = [
  'Billing and Payments', 'Customer Service', 'General Inquiry', 'Human Resources',
  'IT Support', 'Product Support', 'Returns and Exchanges', 'Sales and Pre-Sales',
  'Service Outages and Maintenance', 'Technical Support',
];
const priorities = ['low', 'medium', 'high'];
const filters = ['All tickets', 'Awaiting review', 'Reviewed'];
const historyLimit = 100;
const pageSize = 6;
const maxLength = 20_000;
const sample = 'My invoice shows the wrong amount, please correct the billing.';
const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

const icons = {
  desk: 'M3 4h18v16H3zM3 9h18M9 9v11',
  history: 'M4 6h16M4 12h16M4 18h16M8 3v18',
  arrow: 'M4 12h15m-6-6 6 6-6 6',
  link: 'M7 17 17 7M7 7h10v10',
  refresh: 'M20 7v5h-5M4 17v-5h5M5.5 8a7 7 0 0 1 11.6-2.8L20 8m-16 8 2.9 2.8A7 7 0 0 0 18.5 16',
  search: 'M15 15l5 5M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z',
  check: 'm5 12 4 4L19 6',
  chevron: 'm8 5 7 7-7 7',
};

function Icon({ name }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none"
      stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d={icons[name]} />
    </svg>
  );
}

async function request(path, options) {
  const response = await fetch(path, { ...options, signal: AbortSignal.timeout(12000) });
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) {
    throw new Error(data?.error || `Request failed (HTTP ${response.status}).`);
  }
  return data;
}

function send(path, method, body) {
  return request(path, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

function Priority({ value }) {
  return <span className={`priority priority--${value || 'none'}`}>{value || 'Unassigned'}</span>;
}

function TicketStatus({ ticket }) {
  if (ticket.reviewed_at) {
    return <span className="ticket-status reviewed"><Icon name="check" /> Reviewed</span>;
  }
  return <span className={`ticket-status ${ticket.review ? 'flagged' : ''}`}>{ticket.review ? 'Low confidence' : 'Unreviewed'}</span>;
}

function Review({ ticket, busy, onSave }) {
  if (!ticket) {
    return <div className="review-empty">Submit a ticket or select one from the history to review its routing.</div>;
  }
  const confidence = Math.round(ticket.confidence * 100);
  return (
    <>
      <div className="review-context">
        <details>
          <summary title={ticket.text}>{ticket.text}</summary>
          <p>{ticket.text}</p>
        </details>
      </div>
      <dl className="prediction">
        <div><dt>Model queue</dt><dd>{ticket.queue || 'Unassigned'}</dd></div>
        <div><dt>Priority</dt><dd><Priority value={ticket.priority} /></dd></div>
        <div>
          <dt>Confidence</dt>
          <dd className="confidence">{confidence}%</dd>
          <meter aria-label="Model confidence" min="0" max="100" value={confidence} />
        </div>
      </dl>
      {ticket.id ? (
        <form className="review-form" onSubmit={(event) => {
          event.preventDefault();
          onSave(ticket.id, Object.fromEntries(new FormData(event.currentTarget)));
        }}>
          <fieldset disabled={busy}>
            <legend>Final decision</legend>
            <div className="review-fields">
              <label>Queue
                <select name="final_queue" defaultValue={ticket.final_queue ?? ticket.queue ?? ''} required>
                  <option value="" disabled>Select a queue</option>
                  {[...new Set([...queues, ticket.queue, ticket.final_queue].filter(Boolean))].map((queue) => (
                    <option key={queue}>{queue}</option>
                  ))}
                </select>
              </label>
              <label>Priority
                <select name="final_priority" defaultValue={ticket.final_priority ?? ticket.priority ?? ''} required>
                  <option value="" disabled>Select a priority</option>
                  {[...new Set([...priorities, ticket.priority, ticket.final_priority].filter(Boolean))].map((priority) => (
                    <option key={priority} value={priority}>{priority[0].toUpperCase() + priority.slice(1)}</option>
                  ))}
                </select>
              </label>
            </div>
            <div className="review-footer">
              <span className="review-date">
                {ticket.reviewed_at ? <>Reviewed <time dateTime={ticket.reviewed_at}>{dateFormat.format(new Date(ticket.reviewed_at))}</time></> : 'Awaiting review'}
              </span>
              <button className="button button--outline" type="submit"><Icon name="check" /> Save review</button>
            </div>
          </fieldset>
        </form>
      ) : <p className="inline-note" role="status">Storage is unavailable. This prediction can’t be saved or reviewed.</p>}
    </>
  );
}

export default function App() {
  const [draft, setDraft] = useState('');
  const [tickets, setTickets] = useState([]);
  const [health, setHealth] = useState('Connecting');
  const [storage, setStorage] = useState(null);
  const [active, setActive] = useState(null);
  const [selectedId, setSelectedId] = useState(null);
  const [filter, setFilter] = useState(filters[0]);
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const [busy, setBusy] = useState('');
  const [loading, setLoading] = useState(true);
  const [historyError, setHistoryError] = useState('');
  const [intakeError, setIntakeError] = useState('');
  const [reviewMessage, setReviewMessage] = useState(null);
  const [section, setSection] = useState(() => location.hash === '#history' ? 'history' : 'desk');
  const reviewHeading = useRef(null);
  const textarea = useRef(null);

  async function loadHistory() {
    setLoading(true);
    setHistoryError('');
    try {
      const data = await request(`/tickets?limit=${historyLimit}`);
      setTickets(data.tickets);
      setStorage(data.storage);
    } catch (error) {
      setHistoryError(error.message);
    } finally {
      setLoading(false);
    }
  }

  function checkHealth() {
    request('/health').then(() => setHealth('Model online')).catch(() => setHealth('Model unavailable'));
  }

  useEffect(() => {
    loadHistory();
    checkHealth();
    const onHashChange = () => setSection(location.hash === '#history' ? 'history' : 'desk');
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  const ticket = active || tickets.find((item) => item.id === selectedId) || tickets[0];
  const term = query.trim().toLowerCase();
  const filtered = tickets.filter((item) => {
    const matchesFilter = filter === filters[0] || Boolean(item.reviewed_at) === (filter === filters[2]);
    const matchesQuery = [`#${item.id}`, item.text, item.queue, item.final_queue, item.priority, item.final_priority]
      .some((value) => value?.toLowerCase().includes(term));
    return matchesFilter && matchesQuery;
  });
  const pageIndex = Math.min(page, Math.max(0, Math.ceil(filtered.length / pageSize) - 1));
  const visible = filtered.slice(pageIndex * pageSize, (pageIndex + 1) * pageSize);

  async function triage(event) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || busy || loading) return;
    setBusy('triage');
    setIntakeError('');
    try {
      const prediction = await send('/predict', 'POST', { text });
      const next = { ...prediction, id: prediction.ticket_id, text };
      setActive(next);
      setSelectedId(next.id);
      setDraft('');
      setReviewMessage(null);
      setHealth('Model online');
      if (next.id) {
        setTickets((items) => [next, ...items].slice(0, historyLimit));
        setStorage(true);
        setPage(0);
      } else {
        setStorage(false);
      }
      reviewHeading.current?.focus();
    } catch (error) {
      setIntakeError(error.message);
      checkHealth();
    } finally {
      setBusy('');
    }
  }

  async function saveReview(id, decision) {
    if (busy || loading) return;
    setBusy('review');
    setReviewMessage(null);
    try {
      const saved = await send(`/tickets/${id}/review`, 'PATCH', decision);
      setTickets((items) => items.map((item) => item.id === id ? saved : item));
      setActive(saved);
      setReviewMessage({ text: 'Review saved.' });
      reviewHeading.current?.focus();
    } catch (error) {
      setReviewMessage({ text: error.message, error: true });
    } finally {
      setBusy('');
    }
  }

  function openTicket(item) {
    setActive(null);
    setSelectedId(item.id);
    setReviewMessage(null);
    reviewHeading.current?.focus();
  }

  return (
    <div className="app">
      <a className="skip-link" href="#main-content">Skip to triage desk</a>
      <aside className="rail">
        <a className="brand" href="#desk">
          <span className="brand-mark" aria-hidden="true"><span /></span>
          <span>Ticket Triage<small>Support workspace</small></span>
        </a>
        <nav aria-label="Workspace">
          <a href="#desk" aria-current={section === 'desk' ? 'location' : undefined}><Icon name="desk" /> Triage desk</a>
          <a href="#history" aria-current={section === 'history' ? 'location' : undefined}><Icon name="history" /> Ticket history</a>
        </nav>
        <div className="rail-foot">
          <span className={`service-dot ${storage === true ? 'is-online' : ''}`} />
          {storage === true ? 'Storage connected' : storage === false ? 'Storage unavailable' : 'Storage status unknown'}
        </div>
      </aside>

      <div className="workspace">
        <header className="topbar">
          <span>Workspace <span className="breadcrumb-divider">/</span> <strong>{section === 'history' ? 'Ticket history' : 'Triage desk'}</strong></span>
          <span className="health" role="status"><span className={`service-dot ${health === 'Model online' ? 'is-online' : ''}`} />{health}</span>
        </header>

        <main id="main-content" tabIndex={-1}>
          <section className="hero" id="desk" aria-labelledby="desk-title">
            <div className="hero-copy">
              <h1 id="desk-title">Triage desk<span>.</span></h1>
              <p>Route incoming support tickets and review where they go.</p>
            </div>
            <div className="dispatch-art" aria-hidden="true">
              <div className="dispatch-track"><i /><i /><i /></div>
              <div className="paper paper-back"><i /><i /><i /></div>
              <div className="paper paper-front"><span /><i /><i /><i /></div>
            </div>
          </section>

          <div className="workbench">
            <section className="panel intake" aria-labelledby="intake-title">
              <div className="panel-head"><h2 id="intake-title">New ticket</h2></div>
              <form className="intake-form" onSubmit={triage}>
                <label htmlFor="ticket-message">Customer message</label>
                <textarea id="ticket-message" ref={textarea} value={draft}
                  onChange={(event) => setDraft(event.target.value)}
                  readOnly={busy === 'triage'} required maxLength={maxLength}
                  placeholder="Paste the customer’s message here…" />
                <div className="editor-meta">
                  <button className="text-button" type="button" disabled={Boolean(busy) || Boolean(draft)}
                    onClick={() => { setDraft(sample); textarea.current?.focus(); }}>Use a sample <Icon name="link" /></button>
                  <span className="mono">{draft.length.toLocaleString()} / 20,000</span>
                </div>
                {intakeError && <p className="inline-note error" role="alert">{intakeError}</p>}
                <div className="intake-footer">
                  <button className="button button--primary" type="submit" disabled={!draft.trim() || Boolean(busy) || loading}>
                    {busy === 'triage' ? 'Triaging…' : 'Triage ticket'} <Icon name="arrow" />
                  </button>
                </div>
              </form>
            </section>

            <section className="panel review" aria-labelledby="review-title" aria-busy={busy === 'review'}>
              <div className="panel-head">
                <h2 id="review-title" ref={reviewHeading} tabIndex={-1}>Review ticket</h2>
                {ticket?.id && <span className="ticket-id mono">#{ticket.id}</span>}
              </div>
              <Review key={`${ticket?.id}-${ticket?.reviewed_at}`} ticket={ticket} busy={Boolean(busy) || loading} onSave={saveReview} />
              {reviewMessage && <p className={`review-message ${reviewMessage.error ? 'error' : ''}`}
                role={reviewMessage.error ? 'alert' : 'status'}>{reviewMessage.text}</p>}
            </section>
          </div>

          <section className="history" id="history" aria-labelledby="history-title" aria-busy={loading}>
            <div className="history-head">
              <div><h2 id="history-title">Ticket history</h2><p>Latest {historyLimit} stored tickets</p></div>
              <div className="history-tools">
                <label className="search"><Icon name="search" /><input type="search" aria-label="Search tickets"
                  placeholder="Search tickets" value={query} onChange={(event) => { setQuery(event.target.value); setPage(0); }} /></label>
                <button className="button button--outline icon-button" type="button"
                  aria-label="Refresh history" title="Refresh history" disabled={loading || Boolean(busy)} onClick={() => {
                    if (active?.id) setActive(null);
                    setReviewMessage(null);
                    loadHistory();
                    checkHealth();
                  }}><Icon name="refresh" /></button>
              </div>
            </div>
            <div className="ledger">
              <div className="filters" role="group" aria-label="Filter ticket history">
                {filters.map((label) => <button key={label} type="button" aria-pressed={filter === label}
                  onClick={() => { setFilter(label); setPage(0); }}>{label}</button>)}
              </div>
              {historyError && <p className="inline-note error" role="alert">Couldn’t load history. {historyError}</p>}
              {!visible.length ? <p className="list-empty" role="status">
                {loading ? 'Loading tickets…' : storage === false ? 'Ticket storage is unavailable.' : tickets.length ? 'No tickets match your search or filter.' : 'No stored tickets yet.'}
              </p> : (
                <>
                  <table>
                    <thead><tr><th scope="col">Ticket</th><th scope="col">Queue</th><th scope="col">Priority</th><th scope="col">Review</th></tr></thead>
                    <tbody>
                      {visible.map((item) => (
                        <tr key={item.id} className={item.id === ticket?.id ? 'selected-row' : ''}>
                          <td><button className="row-ticket" type="button" disabled={Boolean(busy) || loading}
                            aria-label={`Open ticket #${item.id}`} aria-current={item.id === ticket?.id ? 'true' : undefined}
                            onClick={() => openTicket(item)}>
                            <span className="mono">#{item.id}</span><span className="ticket-excerpt">{item.text}</span>
                          </button><div className="mobile-status"><TicketStatus ticket={item} /></div></td>
                          <td>{item.final_queue ?? item.queue ?? 'Unassigned'}</td>
                          <td><Priority value={item.final_priority ?? item.priority} /></td>
                          <td><TicketStatus ticket={item} /></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="pagination">
                    <span className="mono">{pageIndex * pageSize + 1}–{pageIndex * pageSize + visible.length} of {filtered.length}</span>
                    <div>
                      <button className="button button--outline icon-button previous" type="button" aria-label="Previous page"
                        disabled={pageIndex === 0} onClick={() => setPage(pageIndex - 1)}><Icon name="chevron" /></button>
                      <button className="button button--outline icon-button" type="button" aria-label="Next page"
                        disabled={(pageIndex + 1) * pageSize >= filtered.length} onClick={() => setPage(pageIndex + 1)}><Icon name="chevron" /></button>
                    </div>
                  </div>
                </>
              )}
            </div>
          </section>
        </main>
      </div>
    </div>
  );
}
