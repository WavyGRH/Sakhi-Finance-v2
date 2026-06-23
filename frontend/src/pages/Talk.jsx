import { useState, useEffect, useRef } from "react";
import { useApp } from "../App.jsx";
import { speak, cancelSpeech } from "../voice";
import { startRecording, transcribe, classifyAnswer, micSupported } from "../recorder";
import { fetchQuestions, parseSample, uploadUpi, submitScore, explain } from "../api/client";

const SAMPLES = ["excellent", "good", "borderline", "risky"];

export default function Talk() {
  const { t, lang, flow, setFlow } = useApp();
  const [step, setStep] = useState("greet"); // greet | upi | test | scoring | result | officer
  const [msgs, setMsgs] = useState([]); // {who:'sakhi'|'user', text}
  const [questions, setQuestions] = useState([]);
  const [qi, setQi] = useState(0);
  const [answers, setAnswers] = useState({});
  const [upi, setUpi] = useState(null);
  const [result, setResult] = useState(null);
  const [recording, setRecording] = useState(false);
  const [heard, setHeard] = useState("");
  const [busy, setBusy] = useState(false);

  const recRef = useRef(null);
  const fileRef = useRef(null);
  const saidKey = useRef("");
  const scoredRef = useRef(false);

  const sakhiSay = (text) => setMsgs((m) => [...m, { who: "sakhi", text }]);
  const userSay = (text) => setMsgs((m) => [...m, { who: "user", text }]);

  // Speak a prompt once per (key); re-speaks when language changes.
  function say(key, text) {
    if (!text || saidKey.current === key) return;
    saidKey.current = key;
    sakhiSay(text);
    speak(text, lang);
  }

  function resultText(r) {
    const score = Math.round((1 - r.pd_score) * 100);
    let s = `${t.talkScoreSays} ${score}. ${t.talkTierSays} ${r.tier}. `;
    s += r.loan_amount > 0
      ? `${t.talkEligibleSays} ${r.loan_amount.toLocaleString("en-IN")}.`
      : t.talkNotEligible;
    return s;
  }

  // Sakhi speaks the right line whenever the step / question / language changes.
  useEffect(() => {
    if (step === "greet") say(`greet:${lang}`, t.talkGreet);
    else if (step === "upi") say(`upi:${lang}`, t.talkUpiAsk);
    else if (step === "test" && questions[qi]) {
      const q = questions[qi];
      const opts = Object.entries(q.options).map(([k, v]) => `${k}. ${v}`).join(". ");
      say(`q${qi}:${lang}`, `${q.prompt} ${opts}`);
    } else if (step === "scoring") say(`scoring:${lang}`, t.talkScoring);
    else if (step === "result" && result) say(`result:${lang}`, resultText(result));
    else if (step === "officer") say(`officer:${lang}`, t.talkOfficerInvite);
  }, [step, qi, lang, questions, result]); // eslint-disable-line

  // If the user switches language mid-test, re-fetch the questions in the new language so the
  // displayed text, the spoken prompt, and the answer classification all stay in sync.
  useEffect(() => {
    if (step === "test") {
      fetchQuestions(lang).then((d) => setQuestions(d.questions)).catch(() => {});
    }
  }, [lang]); // eslint-disable-line

  // Score once all answers are in.
  useEffect(() => {
    if (step !== "scoring" || scoredRef.current) return;
    scoredRef.current = true;
    (async () => {
      setBusy(true);
      try {
        const psych_responses = Object.entries(answers).map(([qid, ans]) => ({ question_id: qid, answer: ans }));
        const r = await submitScore({
          name: "Voice Applicant", age: 30, dependents: 2, language: lang,
          psych_responses, upi_features: upi,
        });
        setResult(r);
        setFlow({ ...flow, result: r });
        setStep("result");
      } catch (e) {
        say(`scoreerr-${Date.now()}`, t.talkReask);
      } finally {
        setBusy(false);
      }
    })();
  }, [step]); // eslint-disable-line

  async function chooseUpi(loader) {
    setBusy(true);
    try {
      const feats = await loader();
      setUpi(feats);
      const data = await fetchQuestions(lang);
      setQuestions(data.questions);
      setQi(0);
      sakhiSay(t.talkParsed);
      speak(t.talkParsed, lang);
      saidKey.current = "parsed";
      setStep("test");
    } catch (e) {
      say(`upierr-${Date.now()}`, t.talkReask);
    } finally {
      setBusy(false);
    }
  }

  function selectAnswer(qid, key) {
    setAnswers((a) => ({ ...a, [qid]: key }));
    setHeard("");
    if (qi < questions.length - 1) setQi(qi + 1);
    else setStep("scoring");
  }

  async function onMic() {
    if (!micSupported()) {
      say(`nomic-${Date.now()}`, t.talkNoMic);
      return;
    }
    if (recording) {
      setRecording(false);
      setBusy(true);
      try {
        const blob = await recRef.current.stop();
        const text = await transcribe(blob, lang);
        setHeard(text);
        userSay(text);
        if (step === "test") {
          const q = questions[qi];
          const key = await classifyAnswer(q.prompt, q.options, text, lang);
          if (key) selectAnswer(q.id, key);
          else say(`reask${qi}-${Date.now()}`, t.talkReask);
        } else if (step === "officer") {
          const r = await explain({ application_id: result.application_id, question: text, language: lang, history: [] });
          say(`ans-${Date.now()}`, r.reply);
        }
      } catch (e) {
        say(`micerr-${Date.now()}`, t.talkReask);
      } finally {
        setBusy(false);
      }
    } else {
      cancelSpeech();
      try {
        recRef.current = await startRecording();
        setRecording(true);
      } catch (e) {
        say(`nomic-${Date.now()}`, t.talkNoMic);
      }
    }
  }

  function restart() {
    cancelSpeech();
    saidKey.current = "";
    scoredRef.current = false;
    setMsgs([]); setQuestions([]); setQi(0); setAnswers({});
    setUpi(null); setResult(null); setHeard(""); setRecording(false);
    setStep("greet");
  }

  const q = step === "test" ? questions[qi] : null;
  const micActive = step === "test" || step === "officer";

  return (
    <div className="talk">
      <div className="chat talk-chat">
        {msgs.map((m, i) => (
          <div key={i} className={"bubble " + (m.who === "user" ? "user" : "assistant")}>{m.text}</div>
        ))}
        {busy && <div className="bubble assistant muted">…</div>}
      </div>

      {heard && (step === "test" || step === "officer") && (
        <div className="heard">{t.talkHeard}: "{heard}"</div>
      )}

      {step === "greet" && (
        <button className="btn" onClick={() => setStep("upi")}>🎤 {t.talkStart}</button>
      )}

      {step === "upi" && (
        <div className="card">
          <div className="sample-grid">
            {SAMPLES.map((s) => (
              <button key={s} className="option-btn" disabled={busy} onClick={() => chooseUpi(() => parseSample(s))}>
                {t.talkUseSample}: {s}
              </button>
            ))}
          </div>
          <input
            ref={fileRef} type="file" accept="application/pdf" style={{ display: "none" }}
            onChange={(e) => e.target.files[0] && chooseUpi(() => uploadUpi(e.target.files[0]))}
          />
          <button className="btn secondary" disabled={busy} onClick={() => fileRef.current?.click()}>
            📄 {t.chooseFile}
          </button>
        </div>
      )}

      {step === "test" && q && (
        <div className="card">
          <div style={{ fontSize: 11, color: "var(--muted)", marginBottom: 8 }}>
            {qi + 1} / {questions.length} · {q.construct}
          </div>
          {Object.entries(q.options).map(([k, label]) => (
            <button key={k} className="option-btn" disabled={busy} onClick={() => selectAnswer(q.id, k)}>
              <strong>{k}.</strong> {label}
            </button>
          ))}
          <div style={{ fontSize: 12, color: "var(--muted)", textAlign: "center", margin: "6px 0" }}>{t.talkTap}</div>
        </div>
      )}

      {step === "result" && result && (
        <>
          <div className="card score-hero">
            <div className="label">{t.yourTier}</div>
            <div className="score">{Math.round((1 - result.pd_score) * 100)}</div>
            <div style={{ marginTop: 8 }}>
              <span className={`tier-badge tier-${result.tier}`}>Tier {result.tier}</span>
            </div>
            {result.loan_amount > 0 && (
              <div style={{ marginTop: 12, fontSize: 13, color: "var(--muted)" }}>
                {t.eligibleFor}: <strong style={{ color: "var(--primary-dark)" }}>₹ {result.loan_amount.toLocaleString("en-IN")}</strong>
              </div>
            )}
          </div>
          <button className="btn" onClick={() => setStep("officer")}>🎤 {t.talkAsk}</button>
        </>
      )}

      {micActive && (
        <button
          className={"mic-btn" + (recording ? " recording" : "")}
          onClick={onMic}
          disabled={busy && !recording}
        >
          {recording ? `⏺ ${t.talkListening}` : `🎤 ${t.talkSpeak}`}
        </button>
      )}

      {step !== "greet" && (
        <button className="btn secondary" style={{ marginTop: 10 }} onClick={restart}>↺ {t.talkRestart}</button>
      )}
    </div>
  );
}
