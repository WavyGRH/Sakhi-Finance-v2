import { useState, useEffect, useRef } from "react";
import { useApp } from "../App.jsx";
import { FEATURE_LABELS } from "../i18n/strings";
import { whatif } from "../api/client";

// The actionable, monotonic features (mirrors RISK_REDUCING_SIGN on the backend).
const SLIDERS = [
  { key: "savings_ratio", min: -0.1, max: 0.6, step: 0.01, pct: true },
  { key: "bill_on_time_ratio", min: 0, max: 1, step: 0.01, pct: true },
  { key: "income_regularity", min: 0, max: 1, step: 0.01, pct: true },
  { key: "psychometric_score", min: 0, max: 1, step: 0.01, pct: true },
  { key: "discretionary_spend_ratio", min: 0, max: 1, step: 0.01, pct: true },
  { key: "atm_withdrawal_ratio", min: 0, max: 1, step: 0.01, pct: true },
  { key: "emi_count", min: 0, max: 5, step: 1, pct: false },
];

export default function WhatIf({ applicationId, baseFeatures }) {
  const { t, lang } = useApp();
  const labels = FEATURE_LABELS[lang];

  const [vals, setVals] = useState(() => {
    const init = {};
    SLIDERS.forEach((s) => { init[s.key] = baseFeatures?.[s.key] ?? s.min; });
    return init;
  });
  const [res, setRes] = useState(null);
  const timer = useRef();

  useEffect(() => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      whatif({ application_id: applicationId, overrides: vals }).then(setRes).catch(() => {});
    }, 300);
    return () => clearTimeout(timer.current);
  }, [vals, applicationId]);

  const fmt = (s, v) => (s.pct ? Math.round(v * 100) + "%" : v);

  return (
    <div className="card">
      <h2>{t.whatIfTitle}</h2>
      <p style={{ marginTop: 0 }}>{t.whatIfSub}</p>

      {SLIDERS.map((s) => (
        <div key={s.key} className="whatif-row">
          <div className="whatif-label">
            <span>{labels[s.key] || s.key}</span>
            <strong>{fmt(s, vals[s.key])}</strong>
          </div>
          <input
            type="range"
            min={s.min}
            max={s.max}
            step={s.step}
            value={vals[s.key]}
            onChange={(e) => setVals({ ...vals, [s.key]: parseFloat(e.target.value) })}
          />
        </div>
      ))}

      {res && (
        <div className="whatif-result">
          {t.whatIfResult}{" "}
          <span className={`tier-badge tier-${res.tier}`}>Tier {res.tier}</span>{" "}
          <strong>{res.score}/100</strong>
          {res.loan_amount > 0 && <> &middot; ₹ {res.loan_amount.toLocaleString("en-IN")}</>}
        </div>
      )}
    </div>
  );
}
