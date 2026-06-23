import { useState, useEffect } from "react";
import { useLocation } from "react-router-dom";
import { useApp } from "../App.jsx";
import { getMetrics, getFairness } from "../api/client";
import { FEATURE_LABELS } from "../i18n/strings";

// Live "judge panel": where you are in the flow, the persistent trust card (pulled from the
// real model + fairness endpoints), and the latest decision once one exists.
export default function ContextPanel() {
  const { t, lang, flow } = useApp();
  const { pathname } = useLocation();
  const [metrics, setMetrics] = useState(null);
  const [fair, setFair] = useState(null);

  useEffect(() => {
    getMetrics().then(setMetrics).catch(() => {});
    getFairness().then(setFair).catch(() => {});
  }, []);

  const stepLabel = (t.steps && (t.steps[pathname] || t.steps[pathname.replace(/\/$/, "")])) || (t.steps && t.steps["/"]) || "";
  const r = flow.result;
  const labels = FEATURE_LABELS[lang];
  const drv = r && r.top_drivers && r.top_drivers[0];

  return (
    <aside className="context-panel">
      <div className="ctx-card">
        <div className="ctx-h">{t.ctxWhere}</div>
        <div className="ctx-step">{stepLabel}</div>
      </div>

      <div className="ctx-card">
        <div className="ctx-h">{t.ctxTrust}</div>
        {metrics && (
          <>
            <div className="ctx-row"><span>{t.ctxAuc}</span><strong>{metrics.auc.toFixed(2)}</strong></div>
            <div className="ctx-row"><span>{t.ctxEce}</span><strong>{metrics.ece_calibrated.toFixed(3)}</strong></div>
            <div className="ctx-row"><span>{t.ctxMono}</span><strong>{Object.keys(metrics.monotone_constraints).length}/9</strong></div>
          </>
        )}
        {fair && (
          <>
            <div className="ctx-row">
              <span>{t.ctxFairRegion}</span>
              <span className={"ctx-badge " + (fair.axes.region.sakhi.pass ? "ok" : "warn")}>
                {Math.round(fair.axes.region.sakhi.disparate_impact * 100)}%
              </span>
            </div>
            <div className="ctx-row">
              <span>{t.ctxFairGender}</span>
              <span className={"ctx-badge " + (fair.axes.gender.sakhi.pass ? "ok" : "warn")}>
                {Math.round(fair.axes.gender.sakhi.disparate_impact * 100)}%
              </span>
            </div>
          </>
        )}
        {!metrics && !fair && <div className="ctx-empty">...</div>}
      </div>

      <div className="ctx-card">
        <div className="ctx-h">{t.ctxDecision}</div>
        {r ? (
          <>
            <div className="ctx-decision">
              <span className={`tier-badge tier-${r.tier}`}>Tier {r.tier}</span>
              <span className="ctx-score">{Math.round((1 - r.pd_score) * 100)}</span>
            </div>
            {r.loan_amount > 0 && (
              <div className="ctx-row"><span>{t.eligibleFor}</span><strong>₹ {r.loan_amount.toLocaleString("en-IN")}</strong></div>
            )}
            {drv && <div className="ctx-row"><span>{t.ctxTopDriver}</span><span>{labels[drv.feature] || drv.label}</span></div>}
          </>
        ) : (
          <div className="ctx-empty">{t.ctxNoDecision}</div>
        )}
      </div>
    </aside>
  );
}
