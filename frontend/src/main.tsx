import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import { ApiError, createLink, destination, listLinks, lookupLink, shortAddress, type Link } from "./api";
import "./style.css";

function App() {
  const [input, setInput] = useState("");
  const [fieldError, setFieldError] = useState("");
  const [existing, setExisting] = useState<Link | null>(null);
  const [notice, setNotice] = useState("");
  const [writeError, setWriteError] = useState("");
  const [saving, setSaving] = useState(false);
  const [links, setLinks] = useState<Link[] | null>(null);
  const [listError, setListError] = useState("");
  const [copyNotice, setCopyNotice] = useState("");

  const inputRef = useRef<HTMLInputElement>(null);
  const draftVersion = useRef(0);
  const listVersion = useRef(0);
  const pendingLookup = useRef<AbortController | null>(null);
  const inFlight = useRef(false);
  const openRefreshTimer = useRef<number | undefined>(undefined);

  const refresh = useCallback(async () => {
    const version = ++listVersion.current;
    setListError("");
    try {
      const result = await listLinks();
      if (version === listVersion.current) setLinks(result.links);
    } catch {
      if (version === listVersion.current) setListError("Couldn't load your links.");
    }
  }, []);

  useEffect(() => {
    const onReturn = () => {
      if (!document.hidden) void refresh();
    };
    const onPageShow = (event: PageTransitionEvent) => {
      if (event.persisted) onReturn();
    };
    void refresh();
    document.addEventListener("visibilitychange", onReturn);
    window.addEventListener("focus", onReturn);
    window.addEventListener("pageshow", onPageShow);
    return () => {
      listVersion.current++;
      window.clearTimeout(openRefreshTimer.current);
      document.removeEventListener("visibilitychange", onReturn);
      window.removeEventListener("focus", onReturn);
      window.removeEventListener("pageshow", onPageShow);
    };
  }, [refresh]);

  useEffect(() => {
    const parsed = destination.safeParse(input);
    if (!parsed.success) return;
    const version = draftVersion.current;
    const controller = new AbortController();
    pendingLookup.current = controller;
    const timer = window.setTimeout(async () => {
      if (controller.signal.aborted) return;
      try {
        const { link } = await lookupLink(parsed.data, controller.signal);
        if (!controller.signal.aborted && version === draftVersion.current) setExisting(link);
      } catch {
        // Destination lookup is advisory. The create request can still resolve it.
      }
    }, 350);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
      if (pendingLookup.current === controller) pendingLookup.current = null;
    };
  }, [input]);

  function updateInput(value: string) {
    draftVersion.current++;
    pendingLookup.current?.abort();
    setInput(value);
    setExisting(null);
    setFieldError("");
    setWriteError("");
    setNotice("");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    const result = destination.safeParse(input);
    if (!result.success) {
      setFieldError(result.error.issues[0].message);
      inputRef.current?.focus();
      return;
    }
    const version = draftVersion.current;
    pendingLookup.current?.abort();
    inFlight.current = true;
    setSaving(true);
    setFieldError("");
    setWriteError("");
    setNotice("");
    try {
      const { link, created } = await createLink(result.data);
      if (version === draftVersion.current) {
        setExisting(link);
        setNotice(created ? "Short link created" : "This destination already has a short link");
      }
      setLinks((previous) => {
        if (previous?.some((row) => row.id === link.id)) return previous;
        return [link, ...(previous ?? [])].sort((a, b) => b.id - a.id);
      });
      void refresh();
    } catch (error) {
      if (version !== draftVersion.current) return;
      if (error instanceof ApiError && error.field === "destination_url") {
        setFieldError(error.message);
        inputRef.current?.focus();
      } else {
        setWriteError(error instanceof ApiError ? error.message : "Couldn't confirm the short link. Try again.");
      }
    } finally {
      inFlight.current = false;
      setSaving(false);
    }
  }

  function refreshAfterOpen() {
    // Opening a background tab can leave this page focused and visible.
    window.clearTimeout(openRefreshTimer.current);
    openRefreshTimer.current = window.setTimeout(() => void refresh(), 650);
  }

  async function copy(link: Link) {
    try {
      await navigator.clipboard.writeText(shortAddress(link.code));
      setCopyNotice("Short link copied");
    } catch {
      setCopyNotice("Couldn't copy the link. You can select the short address instead.");
    }
  }

  return (
    <main className="workspace">
      <header className="site-header"><a href="/">Pystand</a></header>
      <section className="creation" aria-labelledby="create-heading">
        <h1 id="create-heading">Shorten a link</h1>
        <form noValidate onSubmit={submit} aria-busy={saving}>
          <label htmlFor="destination">Destination URL</label>
          <div className="form-row">
            <input
              id="destination"
              ref={inputRef}
              type="url"
              name="destination_url"
              required
              autoComplete="url"
              placeholder="https://example.com/a-long-link"
              value={input}
              onChange={(event) => updateInput(event.target.value)}
              onBlur={() => {
                const parsed = destination.safeParse(input);
                if (input && !parsed.success) setFieldError(parsed.error.issues[0].message);
              }}
              aria-invalid={fieldError ? true : undefined}
              aria-describedby={fieldError ? "destination-error" : undefined}
            />
            <button className="primary" type="submit" disabled={saving}>
              {saving ? "Creating…" : "Create short link"}
            </button>
          </div>
          {fieldError && <p className="feedback error" id="destination-error" role="alert">{fieldError}</p>}
          {writeError && <p className="feedback error" role="alert">{writeError}</p>}
          <div className="confirmation" role="status">
            {notice && <p className="feedback">{notice}</p>}
            {!notice && existing && <p className="feedback">This destination already has a short link</p>}
            {existing && <a className="short-link" href={shortAddress(existing.code)}>{shortAddress(existing.code)}</a>}
          </div>
        </form>
      </section>
      <section className="link-section" aria-labelledby="links-heading">
        <h2 id="links-heading">Your links</h2>
        {listError && (
          <div className="list-error">
            <p role="alert">{listError}</p>
            <button className="secondary" type="button" onClick={() => void refresh()}>Try again</button>
          </div>
        )}
        {!listError && links === null && <p className="list-message" role="status">Loading links…</p>}
        {!listError && links?.length === 0 && <p className="list-message">No links yet. Create your first short link above.</p>}
        {links && links.length > 0 && (
          <>
            <div className="list-header link-grid" aria-hidden="true">
              <span>Link</span><span>Clicks</span><span>Actions</span>
            </div>
            <ul className="link-list" aria-label="Saved links">
              {links.map((link) => (
                <li className="link-grid link-row" key={link.id}>
                  <div className="link-text">
                    <a className="short-link" href={shortAddress(link.code)}>{shortAddress(link.code)}</a>
                    <span className="original-url">{link.destination_url}</span>
                  </div>
                  <div className="clicks"><span>{link.clicks}</span><span className="click-label">{link.clicks === 1 ? " click" : " clicks"}</span></div>
                  <div className="actions">
                    <button type="button" className="icon-control" aria-label={"Copy short link " + link.code} onClick={() => void copy(link)} title="Copy short link">
                      <span className="copy-icon" aria-hidden="true" />
                    </button>
                    <a className="icon-control" aria-label={"Open short link " + link.code + " in a new tab"} href={shortAddress(link.code)} target="_blank" rel="noopener" onClick={refreshAfterOpen} title="Open short link in a new tab">
                      <span aria-hidden="true">↗</span>
                    </a>
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
        <p className="feedback" role="status">{copyNotice}</p>
      </section>
    </main>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing app root");
createRoot(root).render(<App />);
