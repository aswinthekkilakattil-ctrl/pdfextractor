import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  parseQuestions,
  getParsedQuestions,
  getResults,
  saveParsedQuestions,
} from "../api.js";
import QuestionPreviewCard from "./QuestionPreviewCard.jsx";

// ── Provider toggle ───────────────────────────────────────────────────────────

const PROVIDERS = [
  {
    id: "openrouter",
    label: "OpenRouter",
    sub: "GPT-4o-mini",
    colour: "border-violet-600 bg-violet-900/40 text-violet-300",
    dot: "bg-violet-500",
  },
  {
    id: "deepseek",
    label: "DeepSeek",
    sub: "deepseek-chat",
    colour: "border-cyan-600 bg-cyan-900/40 text-cyan-300",
    dot: "bg-cyan-500",
  },
];

function ProviderToggle({ value, onChange }) {
  return (
    <div className="flex gap-2">
      {PROVIDERS.map((p) => (
        <button
          key={p.id}
          onClick={() => onChange(p.id)}
          className={`flex items-center gap-2 px-3 py-2 rounded-lg border text-xs font-medium transition-all ${
            value === p.id
              ? p.colour + " ring-1 ring-offset-1 ring-offset-gray-950 ring-current"
              : "border-gray-700 bg-gray-800 text-gray-400 hover:text-gray-200"
          }`}
        >
          <span className={`w-2 h-2 rounded-full flex-shrink-0 ${value === p.id ? p.dot : "bg-gray-600"}`} />
          <span>{p.label}</span>
          <span className={`${value === p.id ? "opacity-70" : "opacity-40"}`}>· {p.sub}</span>
        </button>
      ))}
    </div>
  );
}

// ── Section nav pill ─────────────────────────────────────────────────────────

function SectionPill({ label, count, active, onClick }) {
  return (
    <button
      onClick={onClick}
      className={`px-3 py-1 rounded-full text-xs font-semibold border transition-colors ${
        active
          ? "bg-brand-700 border-brand-500 text-white"
          : "bg-gray-800 border-gray-700 text-gray-400 hover:text-gray-200"
      }`}
    >
      {label}
      {count != null && (
        <span className={`ml-1 ${active ? "text-brand-200" : "text-gray-600"}`}>({count})</span>
      )}
    </button>
  );
}

// ── Stats bar ────────────────────────────────────────────────────────────────

function StatsBar({ questions }) {
  const total    = questions.length;
  const answered = questions.filter((q) => q.correct_answer != null).length;
  const diagram  = questions.filter((q) => q.is_diagram_based).length;
  const tita     = questions.filter((q) => q.question_type === "TITA").length;

  return (
    <div className="flex flex-wrap gap-3 text-xs text-gray-400">
      <span>
        <span className="font-semibold text-gray-200">{total}</span> questions
      </span>
      <span className="text-gray-700">|</span>
      <span>
        <span className="font-semibold text-green-400">{answered}</span> answered
      </span>
      <span className="text-gray-700">|</span>
      <span>
        <span className="font-semibold text-cyan-400">{diagram}</span> diagram-based
      </span>
      <span className="text-gray-700">|</span>
      <span>
        <span className="font-semibold text-amber-400">{tita}</span> TITA
      </span>
    </div>
  );
}

// ── Main component ───────────────────────────────────────────────────────────

export default function MockExamGenerator({ fileId, visuals = [], onResultsUpdate }) {
  const [status,           setStatus]           = useState("idle");   // idle | parsing | done | error
  const [questions,        setQuestions]        = useState([]);
  const [error,            setError]            = useState(null);
  const [section,          setSection]          = useState("All");
  const [saving,           setSaving]           = useState(false);
  const [saveMsg,          setSaveMsg]          = useState(null);
  const [provider,         setProvider]         = useState("openrouter");
  const [hasUnsavedChanges, setHasUnsavedChanges] = useState(false);

  // Warn browser on tab close / navigation when there are unsaved edits
  useEffect(() => {
    if (!hasUnsavedChanges) return;
    const handler = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [hasUnsavedChanges]);

  // ── Generate ──────────────────────────────────────────────────────────────

  const handleGenerate = useCallback(async () => {
    if (hasUnsavedChanges && questions.length > 0) {
      if (!window.confirm("You have unsaved edits. Re-generating will discard them. Continue?")) {
        return;
      }
    }
    setStatus("parsing");
    setError(null);
    setSaveMsg(null);
    setHasUnsavedChanges(false);
    try {
      await parseQuestions(fileId, provider);
      // Fetch questions AND re-fetch results (which now has updated used_by_questions
      // from the sequential diagram_set → visual mapping done by the backend).
      const [questionsRes, resultsRes] = await Promise.all([
        getParsedQuestions(fileId),
        getResults(fileId),
      ]);
      setQuestions(questionsRes.data);
      if (onResultsUpdate) onResultsUpdate(resultsRes.data);
      setStatus("done");
    } catch (err) {
      setError(err.response?.data?.detail || err.message || "Parsing failed.");
      setStatus("error");
    }
  }, [fileId, provider, onResultsUpdate, hasUnsavedChanges, questions.length]);

  // ── Edit one question ─────────────────────────────────────────────────────

  const handleChange = useCallback((updated) => {
    setQuestions((prev) =>
      prev.map((q) =>
        q.question_number === updated.question_number ? updated : q
      )
    );
    setSaveMsg(null);
    setHasUnsavedChanges(true);
  }, []);

  // ── Save all ──────────────────────────────────────────────────────────────

  const handleSave = useCallback(async () => {
    setSaving(true);
    setSaveMsg(null);
    try {
      await saveParsedQuestions(fileId, questions);
      setSaveMsg("Saved successfully.");
      setHasUnsavedChanges(false);
    } catch (err) {
      setSaveMsg("Save failed: " + (err.response?.data?.detail || err.message));
    } finally {
      setSaving(false);
    }
  }, [fileId, questions]);

  // ── Section filter ────────────────────────────────────────────────────────

  const sections = useMemo(() => {
    const seen = new Set();
    const out  = ["All"];
    questions.forEach((q) => {
      if (q.section && !seen.has(q.section)) {
        seen.add(q.section);
        out.push(q.section);
      }
    });
    return out;
  }, [questions]);

  const visible = useMemo(
    () => (section === "All" ? questions : questions.filter((q) => q.section === section)),
    [questions, section]
  );

  const countFor = (s) =>
    s === "All" ? questions.length : questions.filter((q) => q.section === s).length;

  // ── IDLE ──────────────────────────────────────────────────────────────────

  if (status === "idle") {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center space-y-4">
        <div className="w-16 h-16 rounded-2xl bg-brand-900/60 border border-brand-700 flex items-center justify-center text-3xl">
          🧠
        </div>
        <h2 className="text-xl font-bold text-gray-100">AI Mock Exam Generator</h2>
        <p className="text-sm text-gray-400 max-w-md">
          Extract all questions from the PDF, auto-detect answers, and generate an editable
          question bank. Diagram-based questions will be flagged and linked to their extracted
          images for manual answer entry.
        </p>
        {visuals.length > 0 && (
          <p className="text-xs text-cyan-400 bg-cyan-900/20 border border-cyan-800 rounded-lg px-3 py-1.5">
            {visuals.length} visual asset{visuals.length !== 1 ? "s" : ""} from extraction will be
            linked to their questions automatically.
          </p>
        )}

        <div className="mt-4 space-y-3 flex flex-col items-center">
          <p className="text-xs text-gray-500">Choose AI provider:</p>
          <ProviderToggle value={provider} onChange={setProvider} />
          <button onClick={handleGenerate} className="btn-primary px-6 py-2">
            Generate Mock Exam
          </button>
        </div>
      </div>
    );
  }

  // ── PARSING ───────────────────────────────────────────────────────────────

  if (status === "parsing") {
    return (
      <div className="flex flex-col items-center justify-center py-20 text-center space-y-4">
        <div className="inline-block w-12 h-12 border-4 border-brand-500 border-t-transparent rounded-full animate-spin" />
        <p className="text-gray-300 font-medium">AI is analysing the exam paper…</p>
        <p className="text-xs text-gray-600">
          Extracting questions, options, answers, passages and section metadata.
          <br />This usually takes 15–45 seconds.
        </p>
      </div>
    );
  }

  // ── ERROR ─────────────────────────────────────────────────────────────────

  if (status === "error") {
    return (
      <div className="flex flex-col items-center justify-center py-16 text-center space-y-4">
        <div className="text-5xl">⚠️</div>
        <h2 className="text-lg font-semibold text-red-400">Generation failed</h2>
        <p className="text-sm text-gray-400 bg-gray-900 border border-gray-800 rounded-lg px-4 py-3 max-w-lg">
          {error}
        </p>
        <button onClick={handleGenerate} className="btn-primary">Retry</button>
      </div>
    );
  }

  // ── DONE — preview ────────────────────────────────────────────────────────

  return (
    <div className="space-y-4">
      {/* ── Toolbar ── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <StatsBar questions={questions} />
        <div className="flex items-center gap-2">
          {saveMsg && (
            <span
              className={`text-xs px-2 py-0.5 rounded ${
                saveMsg.startsWith("Saved")
                  ? "text-green-400 bg-green-900/30 border border-green-700"
                  : "text-red-400 bg-red-900/30 border border-red-700"
              }`}
            >
              {saveMsg}
            </span>
          )}
          <button
            onClick={handleSave}
            disabled={saving}
            className="btn-primary text-xs px-4 py-1.5 disabled:opacity-50"
          >
            {saving ? "Saving…" : "Save Changes"}
          </button>
          <div className="flex items-center gap-2">
            <ProviderToggle value={provider} onChange={setProvider} />
            <button
              onClick={() => { setQuestions([]); handleGenerate(); }}
              className="btn-secondary text-xs"
            >
              Re-generate
            </button>
          </div>
        </div>
      </div>

      {/* ── Section filter pills ── */}
      {sections.length > 2 && (
        <div className="flex flex-wrap gap-2">
          {sections.map((s) => (
            <SectionPill
              key={s}
              label={s}
              count={countFor(s)}
              active={section === s}
              onClick={() => setSection(s)}
            />
          ))}
        </div>
      )}

      {/* ── Section group headers + cards ── */}
      {section === "All" ? (
        sections
          .filter((s) => s !== "All")
          .map((sec) => {
            const qs = questions.filter((q) => q.section === sec);
            if (!qs.length) return null;
            return (
              <SectionGroup
                key={sec}
                sectionName={sec}
                questions={qs}
                visuals={visuals}
                onChange={handleChange}
              />
            );
          })
      ) : (
        <SectionGroup
          sectionName={section}
          questions={visible}
          visuals={visuals}
          onChange={handleChange}
        />
      )}

      {visible.length === 0 && (
        <p className="text-center text-sm text-gray-500 py-12">No questions in this section.</p>
      )}
    </div>
  );
}

// ── Section group ─────────────────────────────────────────────────────────────

function SectionGroup({ sectionName, questions, visuals, onChange }) {
  const SECTION_HEADER = {
    VARC: { label: "Section I — Verbal Ability & Reading Comprehension", colour: "text-violet-400 border-violet-800" },
    DILR: { label: "Section II — Data Interpretation & Logical Reasoning", colour: "text-cyan-400 border-cyan-800" },
    QA:   { label: "Section III — Quantitative Ability",                  colour: "text-amber-400 border-amber-800" },
  };
  const meta = SECTION_HEADER[sectionName] ?? { label: sectionName, colour: "text-gray-300 border-gray-700" };

  // Group by module within section
  const moduleMap = new Map();
  for (const q of questions) {
    const mod = q.module || "General";
    if (!moduleMap.has(mod)) moduleMap.set(mod, []);
    moduleMap.get(mod).push(q);
  }

  return (
    <div className="space-y-4">
      <h3 className={`text-sm font-bold border-b pb-2 ${meta.colour}`}>{meta.label}</h3>
      {[...moduleMap.entries()].map(([mod, qs]) => (
        <div key={mod} className="space-y-3">
          <h4 className="text-xs uppercase tracking-widest text-gray-500 font-semibold pl-1">
            {mod}
          </h4>
          {qs.map((q) => (
            <QuestionPreviewCard
              key={q.question_number}
              question={q}
              visuals={visuals}
              onChange={onChange}
            />
          ))}
        </div>
      ))}
    </div>
  );
}
