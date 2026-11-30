import React, { useState, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import "./sbc.css";
import {MarketDay} from './MarketDay';
const grahas = [
  "Sun",
  "Moon",
  "Mars",
  "Mercury",
  "Jupiter",
  "Venus",
  "Saturn",
  "Rahu",
  "Ketu",
];
const colors = [
  "#c18522",
  "#4b79b9",
  "#ba594d",
  "#377e68",
  "#8b6caa",
  "#a35f85",
  "#596779",
  "#936e4b",
  "#467e88",
];
const fmt = (v: any) => (v == null ? "—" : Number(v).toFixed(2));
const localNow = () =>
  new Date(Date.now() + 19800000).toISOString().slice(0, 16);
async function post(path: string, body: any, signal: AbortSignal) {
  const r = await fetch("/api/sbc/" + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal: AbortSignal.any([signal, AbortSignal.timeout(27000)]),
  });
  const d = await r.json();
  if (!r.ok)
    throw Error(
      typeof d.detail === "string"
        ? d.detail
        : "Check the date and matching selection.",
    );
  return d;
}
function ScoreGraph({
  rows,
  selected,
  title,
}: {
  rows: any[];
  selected: string[];
  title: string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const vals = rows.flatMap((r) => selected.map((g) => r.scores[g])),
    lo = Math.min(-1, ...vals),
    hi = Math.max(1, ...vals),
    pad = (hi - lo) * 0.1;
  const y = (v: number) => 210 - ((v - lo + pad) / (hi - lo + 2 * pad)) * 180,
    x = (i: number) => 52 + (i / Math.max(1, rows.length - 1)) * 824;
  return (
    <div className="sbc-graph">
      <h3>{title}</h3>
      <svg viewBox="0 0 920 260" role="img" aria-label={title}>
        {[lo, 0, hi]
          .filter((v, i, a) => a.indexOf(v) === i)
          .map((v) => (
            <g key={v}>
              <line x1="52" x2="876" y1={y(v)} y2={y(v)} stroke="#e3e7ec" />
              <text x="42" y={y(v) + 4} textAnchor="end">
                {fmt(v)}
              </text>
            </g>
          ))}
        {selected.map((g) => (
          <polyline
            key={g}
            fill="none"
            stroke={colors[grahas.indexOf(g)]}
            strokeWidth="2"
            points={rows.map((r, i) => `${x(i)},${y(r.scores[g])}`).join(" ")}
          />
        ))}
        {rows.map((r, i) => (
          <rect
            key={i}
            x={x(i) - Math.max(3, 412 / rows.length)}
            y="20"
            width={Math.max(6, 824 / rows.length)}
            height="195"
            fill="transparent"
            onMouseEnter={() => setHover(i)}
            onFocus={() => setHover(i)}
          >
            <title>
              {r.timestamp} ·{" "}
              {selected.map((g) => `${g}: ${fmt(r.scores[g])}`).join(" · ")}
            </title>
          </rect>
        ))}
        {[0, Math.floor(rows.length / 2), rows.length - 1].map((i, j) => (
          <text
            key={j}
            x={x(i)}
            y="240"
            textAnchor={j === 0 ? "start" : j === 2 ? "end" : "middle"}
          >
            {rows[i]?.timestamp.slice(0, 16).replace("T", " ")}
          </text>
        ))}
      </svg>
      <div className="sbc-legend">
        {selected.map((g) => (
          <span key={g}>
            <i style={{ background: colors[grahas.indexOf(g)] }} />
            {g}
          </span>
        ))}
      </div>
      <p className="sbc-hover" aria-live="polite">
        {hover == null
          ? "Hover over the graph to inspect an observation."
          : `${rows[hover]?.timestamp.replace("T", " ").slice(0, 16)} IST · ${selected.map((g) => `${g} ${fmt(rows[hover]?.scores[g])}`).join(" · ")}`}
      </p>
    </div>
  );
}
export function SBCWorkspace() {
  const [when, setWhen] = useState(localNow),
    [selected, setSelected] = useState(grahas),
    [scope, setScope] = useState("all");
  const [mode, setMode] = useState("exact"),
    [fields, setFields] = useState(["nakshatra", "score", "motion"]),
    [minimum, setMinimum] = useState(1),
    [offset, setOffset] = useState(0),
    [first, setFirst] = useState("1995-01-01"),
    [tolerance, setTolerance] = useState(0.1);
  const [inspected, setInspected] = useState<string | null>(null);
  const raw = JSON.stringify({
    timestamp: when + ":00+05:30",
    grahas: selected,
    scope,
  });
  const [key, setKey] = useState(raw);
  useEffect(() => {
    const timer = setTimeout(() => setKey(raw), 300);
    return () => clearTimeout(timer);
  }, [raw]);
  const body = JSON.parse(key);
  const valid = selected.length > 0 && !!when;
  const data = useQuery({
    queryKey: ["sbc", key],
    queryFn: ({ signal }) => post("explore", body, signal),
    enabled: valid,
    staleTime: 300000,
  });
  const search = {
    ...body,
    mode,
    fields,
    minimum: Math.min(minimum, Math.max(1, selected.length)),
    first,
    offset,
    longitude_tolerance: tolerance,
  };
  useEffect(
    () => setOffset(0),
    [key, mode, JSON.stringify(fields), minimum, first, tolerance],
  );
  const matches = useQuery({
    queryKey: ["sbc-matches", JSON.stringify(search)],
    queryFn: ({ signal }) => post("matches", search, signal),
    enabled: valid && fields.length > 0 && data.isSuccess && raw === key,
    staleTime: 300000,
  });
  const inspect = useQuery({
    queryKey: ["sbc-inspect", inspected, key],
    queryFn: ({ signal }) =>
      post("explore", { ...body, timestamp: inspected }, signal),
    enabled: !!inspected,
    staleTime: 300000,
  });
  const d = data.data,
    m = matches.data,
    s = d?.selected,
    summary = m?.summary;
  const toggle = (
    values: string[],
    value: string,
    set: (v: string[]) => void,
  ) =>
    set(
      values.includes(value)
        ? values.filter((x) => x !== value)
        : [...values, value],
    );
  return (
    <div className="sbc-page">
      <header className="sbc-header">
        <a href="/">NIFTY Research</a>
        <nav>
          <a href="/">KP workspace</a>
          <a className="active" href="/SBC">
            SBC workspace
          </a>
        </nav>
        <span>Private research</span>
      </header>
      <main className="sbc-main">
        <div className="sbc-title">
          <div>
            <p className="sbc-eyebrow">SARVATOBHADRA CHAKRA</p>
            <h1>Grahas, interactions & recurring patterns.</h1>
            <p>
              Explore your workbook’s SBC method across dates, with a separate
              score for every reference graha.
            </p>
          </div>
          <span className="sbc-method">SBC · Lahiri · True nodes</span>
        </div>
        <section className="sbc-controls">
          <div className="sbc-controlrow">
            <label>
              Date
              <input
                aria-label="SBC date"
                type="date"
                value={when.slice(0, 10)}
                min="1995-01-01"
                max="2100-12-31"
                onChange={(e) => {
                  if (e.target.value) setWhen(e.target.value + when.slice(10));
                }}
              />
            </label>
            <label>
              Time · IST
              <input
                aria-label="SBC time"
                type="time"
                value={when.slice(11)}
                onChange={(e) => {
                  if (e.target.value)
                    setWhen(when.slice(0, 11) + e.target.value);
                }}
              />
            </label>
            <button onClick={() => setWhen(localNow())}>Today / now</button>
            <label>
              Influencing grahas
              <select
                aria-label="Influencing grahas"
                value={scope}
                onChange={(e) => setScope(e.target.value)}
              >
                <option value="all">All nine affect selected references</option>
                <option value="selected">
                  Selected grahas affect each other only
                </option>
              </select>
            </label>
          </div>
          <div className="sbc-selector">
            <strong>Reference grahas</strong>
            <button onClick={() => setSelected(grahas)}>Select all</button>
            <button onClick={() => setSelected([])}>Clear</button>
            <span>{selected.length} of 9 selected</span>
          </div>
          <div className="sbc-chips">
            {grahas.map((g, i) => (
              <label
                key={g}
                style={{ "--graha": colors[i] } as React.CSSProperties}
              >
                <input
                  type="checkbox"
                  checked={selected.includes(g)}
                  onChange={() => toggle(selected, g, setSelected)}
                />
                {g}
              </label>
            ))}
          </div>
          {!valid && <p role="alert">Select at least one reference graha.</p>}
        </section>
      <MarketDay timestamp={when+':00+05:30'}/>
      {data.isFetching && (
          <p role="status">
            Calculating SBC positions, interactions and score timelines…
          </p>
        )}
        {data.isError && <p role="alert">{String(data.error.message)}</p>}
        {d && valid && (
          <>
            <section className="sbc-stats">
              <article>
                <span>Selected-reference average</span>
                <strong>{fmt(s.average)}</strong>
                <small>{s.bias} · workbook score label</small>
              </article>
              <article>
                <span>Reference score total</span>
                <strong>{fmt(s.total)}</strong>
                <small>{body.grahas.length} selected reference grahas</small>
              </article>
              <article>
                <span>Positive / negative / zero scores</span>
                <strong>
                  {Object.values(s.scores).filter((v: any) => v > 0).length} /{" "}
                  {Object.values(s.scores).filter((v: any) => v < 0).length} /{" "}
                  {Object.values(s.scores).filter((v: any) => v === 0).length}
                </strong>
                <small>Graha scores, not NIFTY outcomes</small>
              </article>
            </section>
            <section>
              <div className="sbc-sectionhead">
                <h2>Planetary positions & scores</h2>
                <span>{s.timestamp.slice(0, 16).replace("T", " ")} IST</span>
              </div>
              <div className="sbc-scroll">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Reference graha",
                        "Longitude",
                        "Nakshatra",
                        "Pada",
                        "Motion",
                        "Front / diagonal Vedha",
                        "Net score",
                        "Workbook bias",
                      ].map((x) => (
                        <th key={x}>{x}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {s.grahas
                      .filter((g: any) => body.grahas.includes(g.name))
                      .map((g: any) => (
                        <tr key={g.name}>
                          <td>
                            <b>{g.name}</b>
                          </td>
                          <td>{g.longitude.toFixed(4)}°</td>
                          <td>{g.nakshatra}</td>
                          <td>{g.pada}</td>
                          <td>{g.motion}</td>
                          <td>{g.targets.join(" · ")}</td>
                          <td
                            className={
                              s.scores[g.name] > 0
                                ? "positive"
                                : s.scores[g.name] < 0
                                  ? "negative"
                                  : ""
                            }
                          >
                            {fmt(s.scores[g.name])}
                          </td>
                          <td>
                            {s.biases[g.name]}
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section>
              <h2>Who affects whom?</h2>
              <p>
                Rows give Vedha; columns receive it. Each cell is sign × motion
                weight × hits. Self-hits are zero.
              </p>
              <div className="sbc-scroll">
                <table className="sbc-matrix">
                  <thead>
                    <tr>
                      <th>Affecting ↓ / Reference →</th>
                      {body.grahas.map((g: string) => (
                        <th key={g}>{g}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {grahas
                      .filter(
                        (g) => body.scope === "all" || body.grahas.includes(g),
                      )
                      .map((g) => (
                        <tr key={g}>
                          <th>{g}</th>
                          {body.grahas.map((ref: string) => {
                            const v =
                              s.matrix[grahas.indexOf(g)][grahas.indexOf(ref)];
                            return (
                              <td
                                key={ref}
                                className={
                                  v > 0
                                    ? "positive"
                                    : v < 0
                                      ? "negative"
                                      : "zero"
                                }
                                title={`${g} → ${ref}: ${s.hits[grahas.indexOf(g)][grahas.indexOf(ref)]} hits`}
                              >
                                {fmt(v)}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section>
              <ScoreGraph
                rows={d.intraday}
                selected={body.grahas}
                title="Selected day · 15-minute SBC scores"
              />
            </section>
            <section>
              <ScoreGraph
                rows={d.forecast}
                selected={body.grahas}
                title="Next 60 weekdays · SBC score outlook"
              />
              <p>
                Calculated at 09:15 and 15:15 IST. Weekends excluded; exchange
                holidays included, as in your workbook. Astronomical scores are
                not forecasts of NIFTY price or calibrated market probabilities.
              </p>
            </section>
            <section>
              <h2>Historical SBC matches</h2>
              <p>
                Compare the selected references with earlier dates. Every
                checked field must match for a graha to count.
              </p>
              <div className="sbc-controlrow">
                <label>
                  Matching mode
                  <select
                    aria-label="SBC matching mode"
                    value={mode}
                    onChange={(e) => setMode(e.target.value)}
                  >
                    <option value="exact">Exact · every selected graha</option>
                    <option value="partial">
                      Partial · choose minimum grahas
                    </option>
                  </select>
                </label>
                {mode === "partial" && (
                  <label>
                    Minimum matching grahas
                    <input
                      aria-label="Minimum matching grahas"
                      type="number"
                      min="1"
                      max={selected.length}
                      value={Math.min(minimum, selected.length)}
                      onChange={(e) =>
                        setMinimum(Math.max(1, Number(e.target.value)))
                      }
                    />
                  </label>
                )}
                <label>
                  Search from
                  <input
                    type="date"
                    min="1995-01-01"
                    value={first}
                    onChange={(e) => {
                      if (e.target.value) setFirst(e.target.value);
                    }}
                  />
                </label>
              </div>
              <fieldset>
                <legend>Required matching fields</legend>
                {["nakshatra", "score", "motion", "longitude"].map((f) => (
                  <label key={f}>
                    <input
                      type="checkbox"
                      checked={fields.includes(f)}
                      onChange={() => toggle(fields, f, setFields)}
                    />
                    {f === "score"
                      ? "Net SBC score"
                      : f === "motion"
                        ? "Direct / Vakri"
                        : f === "longitude"
                          ? "Longitude tolerance"
                          : "Nakshatra"}
                  </label>
                ))}
                {fields.includes("longitude") && (
                  <label>
                    Degrees ±
                    <input
                      aria-label="Longitude tolerance"
                      type="number"
                      min="0"
                      max="10"
                      step="0.01"
                      value={tolerance}
                      onChange={(e) => setTolerance(Number(e.target.value))}
                    />
                  </label>
                )}
              </fieldset>
              {!fields.length && (
                <p role="alert">Select at least one matching field.</p>
              )}
              {matches.isFetching && (
                <p role="status">Searching earlier SBC configurations…</p>
              )}
              {matches.isError && <p role="alert">{matches.error.message}</p>}
              {m && fields.length > 0 && (
                <>
                  <p>
                    <b>{m.total.toLocaleString()} matching slots</b> across{" "}
                    {m.days.toLocaleString()} calendar days · {m.coverage.first}
                    –{m.coverage.through} · 09:15 & 15:15 IST.
                  </p>
                  <div className="sbc-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Date / time · IST</th>
                          <th>Matching references</th>
                          <th>Different references</th>
                          <th>Positions & scores</th>
                          <th>Average score</th>
                          <th>Inspect</th>
                        </tr>
                      </thead>
                      <tbody>
                        {m.rows.map((r: any) => (
                          <tr key={r.timestamp}>
                            <td>
                              {r.timestamp.slice(0, 16).replace("T", " ")}
                            </td>
                            <td>{r.matched.join(", ")}</td>
                            <td>{r.different.join(", ") || "None"}</td>
                            <td>
                              {r.grahas.map((g: any) => (
                                <div key={g.name}>
                                  {g.name} · {g.nakshatra} · {fmt(g.score)} ·{" "}
                                  {g.motion}
                                </div>
                              ))}
                            </td>
                            <td>{fmt(r.average)}</td>
                            <td>
                              <button onClick={() => setInspected(r.timestamp)}>
                                View movement ↗
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    {!m.total && (
                      <p>
                        No historical match for these rules. Choose fewer
                        reference grahas or adjust the required fields to
                        explore partial patterns.
                      </p>
                    )}
                  </div>
                  <div className="sbc-pagination">
                    <button
                      disabled={!offset}
                      onClick={() => setOffset(Math.max(0, offset - 25))}
                    >
                      Previous
                    </button>
                    <span>
                      {m.total ? offset + 1 : 0}–
                      {Math.min(offset + 25, m.total)} of {m.total}
                    </span>
                    <button
                      disabled={offset + 25 >= m.total}
                      onClick={() => setOffset(offset + 25)}
                    >
                      Next
                    </button>
                  </div>
                </>
              )}
            </section>
            {m && summary && (
              <section>
                <h2>Matching-pattern summary</h2>
                <p>
                  All {m.total.toLocaleString()} matching slots, not just this
                  page. These describe SBC scores; they do not measure
                  historical NIFTY up/down returns.
                </p>
                <div className="sbc-stats">
                  {[
                    ["Positive scores", summary.positive],
                    ["Negative scores", summary.negative],
                    ["Zero scores", summary.zero],
                  ].map(([label, value]) => (
                    <article key={label}>
                      <span>{label}</span>
                      <strong>{Number(value).toLocaleString()}</strong>
                      <small>
                        {m.total
                          ? fmt((Number(value) / m.total) * 100) +
                            "% of matches"
                          : "No observations"}
                      </small>
                    </article>
                  ))}
                  <article>
                    <span>Mean / median average score</span>
                    <strong>
                      {fmt(summary.mean)} / {fmt(summary.median)}
                    </strong>
                    <small>
                      Each slot has equal weight; repeated slots are dependent.
                    </small>
                  </article>
                </div>
              </section>
            )}
            {inspected && (
              <section className="sbc-inspected">
                <div className="sbc-sectionhead">
                  <h2>Matched day · {inspected.slice(0, 10)}</h2>
                  <button onClick={() => setInspected(null)}>
                    Close selected day
                  </button>
                </div>
                {inspect.isFetching && (
                  <p role="status">Loading matched-day movements…</p>
                )}
                {inspect.isError && <p role="alert">{inspect.error.message}</p>}
                {inspect.data && (
                  <>
                    <p>
                      Matched timestamp: {inspected.slice(11, 16)} IST. Original
                      selection remains {when.replace("T", " ")}.
                    </p>
                    <ScoreGraph
                      rows={inspect.data.intraday}
                      selected={body.grahas}
                      title="Matched day · SBC score movements"
                    />
                    <div className="sbc-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>Time · IST</th>
                            {body.grahas.map((g: string) => (
                              <th key={g}>{g}</th>
                            ))}
                            <th>Average</th>
                          </tr>
                        </thead>
                        <tbody>
                          {inspect.data.intraday.map((r: any) => (
                            <tr key={r.timestamp}>
                              <td>{r.timestamp.slice(11, 16)}</td>
                              {body.grahas.map((g: string) => (
                                <td key={g}>{fmt(r.scores[g])}</td>
                              ))}
                              <td>{fmt(r.average)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}
              </section>
            )}
            <details>
              <summary>Workbook method & verification</summary>
              <p>
                {d.metadata.method}. {d.metadata.validation.checks} saved
                workbook graha rows checked; {d.metadata.validation.mismatches}{" "}
                mismatches. Archive generated {d.metadata.generated_at}.
              </p>
              <p>
                Historical matching searches two daily observations since 1995,
                including non-trading days. It does not search every minute.
                Future scores are calculated astronomical scenarios, not
                forecasts recorded before the fact. Nakshatras use the
                workbook’s 27 equal divisions, with its 28-entry Vedha grid.
              </p>
              <p>
                Saved workbook forecast coverage:{" "}
                {d.metadata.saved_workbook_forecast.join(" to ")}. The chart
                above recalculates 60 weekdays after your selected day.
              </p>
              {d.metadata.sources.map((s: any) => (
                <p key={s.name}>
                  {s.name}
                  <br />
                  <small>SHA-256: {s.sha256}</small>
                </p>
              ))}
            </details>
          </>
        )}
        <footer>
          SBC research outputs · No validated market prediction or trading
          probability is implied.
        </footer>
      </main>
    </div>
  );
}
