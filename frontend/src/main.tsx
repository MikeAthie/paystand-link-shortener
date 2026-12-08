import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { createRoot } from "react-dom/client";
import {
  ApiError, createLink, customCode, destination, listLinks, lookupLink, renameLink, shortAddress, type Link,
} from "./api";
import { readDebounce, useNameAvailability } from "./use-name-availability";
import "./style.css";

type RenameDraft = { link: Link; name: string; latest?: Link };
type Write = { version: number; destination: string } & (
  { kind: "create"; code?: string } |
  { kind: "rename"; code: string; original: Link }
);

const availabilityText = {
  checking: "Checking availability…",
  available: "Available",
  taken: "That name is already in use. Try another.",
  unknown: "Availability unknown",
};

function App() {
  const [input, setInput] = useState("");
  const [fieldError, setFieldError] = useState("");
  const [existing, setExisting] = useState<Link | null>(null);
  const [lookupComplete, setLookupComplete] = useState(false);
  const [customName, setCustomName] = useState("");
  const [rename, setRename] = useState<RenameDraft | null>(null);
  const [nameError, setNameError] = useState("");
  const [notice, setNotice] = useState("");
  const [writeError, setWriteError] = useState("");
  const [saving, setSaving] = useState<Write | null>(null);
  const [recovery, setRecovery] = useState<Write | null>(null);
  const [links, setLinks] = useState<Link[] | null>(null);
  const [listError, setListError] = useState("");
  const [copyNotice, setCopyNotice] = useState("");

  const inputRef = useRef<HTMLInputElement>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const changeRef = useRef<HTMLButtonElement>(null);
  const previouslyEditing = useRef(false);
  const draftVersion = useRef(0);
  const listVersion = useRef(0);
  const pendingLookup = useRef<AbortController | null>(null);
  const inFlight = useRef(false);
  const openRefreshTimer = useRef<number | undefined>(undefined);

  const editing = rename !== null;
  const showCustom = lookupComplete && existing === null;
  const name = rename?.name ?? customName;
  const currentName = rename?.latest?.code ?? rename?.link.code;
  const sameName = editing && name === currentName;
  const availability = useNameAvailability(
    (editing || showCustom) && !sameName && customCode.safeParse(name).success ? name : null,
  );
  const savingCurrent = saving !== null && saving.version === draftVersion.current;
  const savingLabel = recovery ? "Checking saved link…" : editing ? "Saving…" : "Creating…";

  const refresh = useCallback(async () => {
    const version = ++listVersion.current;
    setListError("");
    try {
      const result = await listLinks();
      if (version === listVersion.current) setLinks([...result.links].sort((a, b) => b.id - a.id));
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
        if (!controller.signal.aborted && version === draftVersion.current) {
          setExisting(link);
          setLookupComplete(true);
        }
      } catch {
        // Create can proceed while a destination lookup is unavailable.
      }
    }, readDebounce);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
      if (pendingLookup.current === controller) pendingLookup.current = null;
    };
  }, [input]);

  useEffect(() => {
    if (editing) nameRef.current?.focus();
    else if (previouslyEditing.current) changeRef.current?.focus();
    previouslyEditing.current = editing;
  }, [editing]);

  function updateInput(value: string) {
    draftVersion.current++;
    pendingLookup.current?.abort();
    setInput(value);
    setExisting(null);
    setLookupComplete(false);
    setCustomName("");
    setRename(null);
    setRecovery(null);
    setFieldError("");
    setNameError("");
    setWriteError("");
    setNotice("");
  }

  function startRename(link: Link) {
    const row = links?.find((candidate) => candidate.id === link.id);
    const current = row && row.revision > link.revision ? row : link;
    setExisting(current);
    setRename({ link: current, name: customCode.safeParse(current.code).success ? current.code : "" });
    setNameError("");
    setWriteError("");
    setNotice("");
  }

  function cancelRename() {
    setRename(null);
    setNameError("");
    if (!recovery) setWriteError("");
  }

  function reviewLatest() {
    if (!rename?.latest) return;
    setRename({ link: rename.latest, name: rename.name });
    setNameError("");
    setWriteError("");
    nameRef.current?.focus();
  }

  function updateName(value: string) {
    if (rename) setRename({ ...rename, name: value });
    else setCustomName(value);
    setNameError("");
  }

  function validateName(value: string, required: boolean) {
    if (!required && value === "") return true;
    const parsed = customCode.safeParse(value);
    if (parsed.success) return true;
    setNameError(parsed.error.issues[0].message);
    return false;
  }

  function publish(link: Link) {
    setLinks((previous) => {
      const rows = previous ?? [];
      const old = rows.find((row) => row.id === link.id);
      if (old && old.revision > link.revision) return rows;
      const current = old ? { ...link, clicks: Math.max(old.clicks, link.clicks) } : link;
      return [current, ...rows.filter((row) => row.id !== link.id)].sort((a, b) => b.id - a.id);
    });
    void refresh();
  }

  function confirm(write: Write, link: Link, message: string) {
    publish(link);
    if (write.version !== draftVersion.current) return;
    setExisting(link);
    setLookupComplete(true);
    setCustomName("");
    setRename(null);
    setRecovery(null);
    setNotice(message);
  }

  function reportStale(write: Write, link: Link, message: string) {
    publish(link);
    if (write.version !== draftVersion.current) return;
    setExisting(link);
    setRename((draft) => draft && { ...draft, latest: link });
    setRecovery(null);
    setWriteError(message);
  }

  async function reconcile(write: Write) {
    if (write.version === draftVersion.current) setRecovery(write);
    try {
      const { link } = await lookupLink(write.destination);
      if (write.kind === "create" && link) {
        confirm(write, link, "Short link confirmed");
      } else if (write.kind === "rename" && link?.id === write.original.id && link.code === write.code) {
        confirm(write, link, "Short link changed");
      } else if (write.kind === "rename" && link?.id === write.original.id &&
          link.revision !== write.original.revision) {
        reportStale(write, link, "This short link changed. Review the latest link before saving.");
      } else if (write.version === draftVersion.current) {
        setRecovery(null);
        setWriteError("The change wasn't saved. You can try again.");
      }
    } catch {
      if (write.version === draftVersion.current) {
        setWriteError("Couldn't check whether the change was saved. Check again to continue.");
      }
    }
  }

  async function runWrite(write: Write, checkOnly = false) {
    if (inFlight.current) return;
    inFlight.current = true;
    setSaving(write);
    setFieldError("");
    setNameError("");
    setWriteError("");
    setNotice("");

    try {
      if (checkOnly) {
        await reconcile(write);
      } else if (write.kind === "rename") {
        const { link } = await renameLink(write.original.id, write.code, write.original.revision);
        confirm(write, link, "Short link changed");
      } else {
        const { link, created } = await createLink(write.destination, write.code);
        confirm(write, link, created ? "Short link created" : "This destination already has a short link");
      }
    } catch (error) {
      if (error instanceof ApiError && error.code === "stale_revision" && error.link) {
        reportStale(write, error.link, error.message);
      } else if (!(error instanceof ApiError) || error.status >= 500 || error.code === "stale_revision") {
        await reconcile(write);
      } else if (write.version === draftVersion.current) {
        if (error.field === "destination_url") {
          setFieldError(error.message);
          inputRef.current?.focus();
        } else if (error.field === "custom_code" || error.code === "code_taken") {
          setNameError(error.message);
          nameRef.current?.focus();
        } else {
          setWriteError(error.message);
        }
      }
    } finally {
      inFlight.current = false;
      setSaving(null);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current || recovery || rename?.latest || sameName) return;

    const result = destination.safeParse(input);
    if (!result.success) {
      setFieldError(result.error.issues[0].message);
      inputRef.current?.focus();
      return;
    }

    const code = rename?.name ?? (showCustom ? customName : "");
    if (!validateName(code, editing)) {
      nameRef.current?.focus();
      return;
    }

    pendingLookup.current?.abort();
    const context = { version: draftVersion.current, destination: result.data };
    void runWrite(rename
      ? { ...context, kind: "rename", code, original: rename.link }
      : { ...context, kind: "create", code },
    );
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

  const submitButton = recovery && !savingCurrent
    ? <button className="primary" type="button" disabled={saving !== null}
        onClick={() => void runWrite(recovery, true)}>Check saved link</button>
    : <button className="primary" type="submit" disabled={saving !== null || sameName || Boolean(rename?.latest)}>
        {savingCurrent ? savingLabel : editing ? "Save changes" : "Shorten link"}
        {!savingCurrent && !editing && <span className="button-arrow" aria-hidden="true">→</span>}
      </button>;

  return (
    <div className="workspace">
      <header className="site-header">
        <a className="brand" href="/">
          <span className="brand-mark" aria-hidden="true" />
          <span>Kort</span>
        </a>
        <p className="site-descriptor">URL shortener</p>
      </header>
      <main>
        <section className="creation" aria-labelledby="create-heading">
          <h1 id="create-heading"><span>Shorten</span>{" "}<span>a link</span></h1>
          <form noValidate onSubmit={submit} aria-busy={savingCurrent} onKeyDown={(event) => {
            if (event.key === "Escape" && editing && !savingCurrent) {
              event.preventDefault();
              cancelRename();
            }
          }}>
            <label htmlFor="destination">Destination URL</label>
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
            {fieldError && <p className="feedback error" id="destination-error" role="alert">{fieldError}</p>}
            <div className="confirmation" role="status">
              {notice && <p className="feedback">{notice}</p>}
              {!notice && existing && !editing && <p className="feedback">This destination already has a short link</p>}
              {existing && <a className="short-link" href={shortAddress(existing.code)}>{shortAddress(existing.code)}</a>}
            </div>
            {existing && !editing && (
              <button className="secondary change-link" type="button" ref={changeRef}
                disabled={savingCurrent || recovery !== null} onClick={() => startRename(existing)}>Change short link</button>
            )}
            {(showCustom || editing) && (
              <div className="name-editor">
                <label htmlFor="custom-code">
                  {editing ? "New short link" : <>Custom short link <span className="optional">Optional</span></>}
                </label>
                <div className={nameError ? "name-control invalid" : "name-control"}>
                  <span className="name-prefix" aria-hidden="true">{window.location.host}/</span>
                  <input
                    id="custom-code"
                    name="custom_code"
                    ref={nameRef}
                    type="text"
                    autoComplete="off"
                    autoCapitalize="none"
                    spellCheck={false}
                    value={name}
                    readOnly={savingCurrent || recovery !== null}
                    onChange={(event) => updateName(event.target.value)}
                    onBlur={() => {
                      if (name && !savingCurrent && !nameError) validateName(name, editing);
                    }}
                    aria-invalid={nameError ? true : undefined}
                    aria-describedby={nameError ? "name-error name-hint" : "name-hint"}
                  />
                </div>
                <p className={editing ? "feedback" : "sr-only"} id="name-hint">
                  {editing ? "The old link still works. Both addresses share the click count." : "Leave blank to generate a name."}
                </p>
                <p className={sameName || availability === "available" ? "feedback name-status success" : "feedback name-status"} role="status">
                  {availability === "available" && <span className="status-check" aria-hidden="true" />}
                  {sameName ? "Current name" : availability && availabilityText[availability]}
                </p>
                {nameError && <p className="feedback error" id="name-error" role="alert">{nameError}</p>}
                {rename?.latest && <button className="secondary change-link" type="button"
                  onClick={reviewLatest}>Review latest link</button>}
              </div>
            )}
            {writeError && <p className="feedback error" role="alert">{writeError}</p>}
            <div className="form-actions">
              {submitButton}
              {editing && <button className="secondary" type="button" disabled={savingCurrent}
                onClick={cancelRename}>Cancel</button>}
            </div>
          </form>
        </section>
        <section className="link-section" aria-labelledby="links-heading">
          <div className="list-intro">
            <h2 id="links-heading">Your links</h2>
            {links && links.length > 0 && (
              <p className="saved-count">{links.length} saved {links.length === 1 ? "link" : "links"}</p>
            )}
          </div>
          <div className="list-content">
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
                        <a className="short-link" href={shortAddress(link.code)} aria-label={shortAddress(link.code)}>
                          {window.location.host}/{link.code}
                        </a>
                        <span className="original-url">{link.destination_url}</span>
                      </div>
                      <div className="clicks"><span>{link.clicks}</span><span className="click-label">{link.clicks === 1 ? " click" : " clicks"}</span></div>
                      <div className="actions">
                        <button type="button" className="icon-control" aria-label={"Copy short link " + link.code} onClick={() => void copy(link)} title="Copy short link">
                          <span className="copy-icon" aria-hidden="true" />
                        </button>
                        <a className="icon-control" aria-label={"Open short link " + link.code + " in a new tab"} href={shortAddress(link.code)} target="_blank" rel="noopener" onClick={refreshAfterOpen} title="Open short link in a new tab">
                          <span className="open-icon" aria-hidden="true" />
                        </a>
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )}
            <p className="feedback" role="status">{copyNotice}</p>
          </div>
        </section>
      </main>
      <footer className="site-footer">
        <p>project created exclusively for Paystand recruitment purposes by Miguel Athie</p>
      </footer>
    </div>
  );
}

const root = document.getElementById("root");
if (!root) throw new Error("Missing app root");
createRoot(root).render(<App />);
