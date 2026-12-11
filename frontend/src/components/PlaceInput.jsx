import { useEffect, useRef, useState } from 'react';
import { geocode } from '../api.js';

/** Text input with debounced Nominatim autocomplete via the Django proxy. */
export default function PlaceInput({ label, value, onSelect, placeholder }) {
  const [text, setText] = useState(value?.label ?? '');
  const [results, setResults] = useState([]);
  const [open, setOpen] = useState(false);
  const timer = useRef(null);

  useEffect(() => {
    if (value) setText(value.label);
  }, [value]);

  function handleChange(event) {
    const query = event.target.value;
    setText(query);
    onSelect(null);
    clearTimeout(timer.current);
    if (query.trim().length < 3) {
      setResults([]);
      return;
    }
    timer.current = setTimeout(async () => {
      try {
        const data = await geocode(query);
        setResults(data.results);
        setOpen(true);
      } catch {
        setResults([]);
      }
    }, 350);
  }

  return (
    <label className="field">
      <span>{label}</span>
      <div className="place-input">
        <input
          value={text}
          onChange={handleChange}
          onFocus={() => results.length && setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)}
          placeholder={placeholder}
          autoComplete="off"
        />
        {open && results.length > 0 && (
          <ul className="suggestions">
            {results.map((result) => (
              <li key={`${result.lat},${result.lon}`}>
                <button
                  type="button"
                  onMouseDown={() => {
                    onSelect(result);
                    setText(result.label);
                    setOpen(false);
                  }}
                >
                  {result.label}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </label>
  );
}
