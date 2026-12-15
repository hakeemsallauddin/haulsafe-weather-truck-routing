import { useEffect, useRef, useState } from "react";

/** Place search with debounced autocomplete (Nominatim via Django proxy). */
export default function PlaceInput({ label, value, onChange, placeholder, error }) {
  const [text, setText] = useState(value?.label || "");
  const [results, setResults] = useState([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const timer = useRef(null);
  const boxRef = useRef(null);

  useEffect(() => { setText(value?.label || ""); }, [value]);

  useEffect(() => {
    const close = (e) => { if (!boxRef.current?.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const onType = (next) => {
    setText(next);
    onChange(null);
    clearTimeout(timer.current);
    if (next.trim().length < 2) { setResults([]); setOpen(false); return; }
    timer.current = setTimeout(async () => {
      setLoading(true);
      try {
        // Direct from the browser (hosting IPs get rate-limited by
        // Nominatim); Django proxy remains as fallback.
        let results = [];
        try {
          const url = `https://nominatim.openstreetmap.org/search?format=jsonv2&limit=5&addressdetails=1&q=${encodeURIComponent(next.trim())}`;
          const items = await (await fetch(url)).json();
          results = items.map((item) => {
            const a = item.address || {};
            const label = [item.name || a.city || a.town || a.village, a.state, a.country]
              .filter(Boolean).join(", ") || item.display_name;
            return { label, display_name: item.display_name, lat: Number(item.lat), lon: Number(item.lon) };
          });
        } catch { /* fall through to proxy */ }
        if (!results.length) {
          const res = await fetch(`/api/geocode?q=${encodeURIComponent(next.trim())}`);
          results = (await res.json()).results || [];
        }
        setResults(results);
        setOpen(true);
      } catch {
        setResults([]);
      } finally {
        setLoading(false);
      }
    }, 350);
  };

  return (
    <div className="field" ref={boxRef}>
      <label>{label}</label>
      <div className="place-wrap">
        <input
          value={text}
          placeholder={placeholder}
          onChange={(e) => onType(e.target.value)}
          onFocus={() => results.length && setOpen(true)}
          autoComplete="off"
          aria-label={label}
        />
        {loading && <span className="spinner" aria-hidden="true" />}
        {value && <span className="place-ok" title="Place selected">✓</span>}
      </div>
      {open && results.length > 0 && (
        <ul className="suggestions">
          {results.map((r, i) => (
            <li key={i}>
              <button type="button" onClick={() => { onChange(r); setText(r.label); setOpen(false); }}>
                <strong>{r.label}</strong>
                <small>{r.display_name}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
      {error && <p className="field-error">{error}</p>}
    </div>
  );
}
