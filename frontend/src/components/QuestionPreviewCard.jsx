import React, { useState } from "react";

// ── helpers ──────────────────────────────────────────────────────────────────

const TYPE_LABELS = {
  MCQ_single: "MCQ",
  MCQ_multi:  "MCQ Multi",
  TITA:       "TITA",
  descriptive:"Descriptive",
};

const SECTION_COLOURS = {
  VARC: "bg-violet-900/60 text-violet-300 border-violet-700",
  DILR: "bg-cyan-900/60  text-cyan-300  border-cyan-700",
  QA:   "bg-amber-900/60 text-amber-300 border-amber-700",
};

const sectionColour = (s = "") =>
  SECTION_COLOURS[s.toUpperCase()] ?? "bg-gray-800 text-gray-300 border-gray-600";

// ── Paragraph collapse ───────────────────────────────────────────────────────

function Paragraph({ text }) {
  const [open, setOpen] = useState(false);
  if (!text) return null;
  const preview = text.slice(0, 200) + (text.length > 200 ? "…" : "");
  return (
    <div className="mb-3 text-xs text-gray-400 bg-gray-900/60 border border-gray-700 rounded-lg p-3">
      <button
        onClick={() => setOpen((o) => !o)}
        className="flex items-center gap-1 font-semibold text-gray-300 mb-1"
      >
        <span>{open ? "▾" : "▸"}</span>
        <span>Passage / Paragraph</span>
      </button>
      <p className="leading-relaxed whitespace-pre-wrap">{open ? text : preview}</p>
    </div>
  );
}

// ── Editable text area ───────────────────────────────────────────────────────

function Field({ label, value, onChange, multiline = false }) {
  return (
    <div className="mb-2">
      <label className="block text-[10px] uppercase tracking-wide text-gray-500 mb-0.5">{label}</label>
      {multiline ? (
        <textarea
          value={value ?? ""}
          onChange={(e) => onChange(e.target.value)}
          rows={3}
          className="w-full bg-gray-800 border border-gray-600 rounded px-2 py-1 text-sm text-gray-100 resize-y"
        />
      ) : (
        <input
          value={value ?? ""}
          onChange={(e) => onChange(e.target.value)}
          className="w-full bg-gray-800 border border-gray-600 rounded px-2 py-1 text-sm text-gray-100"
        />
      )}
    </div>
  );
}

// ── Linked diagram image ─────────────────────────────────────────────────────

function DiagramImage({ visuals, questionNumber }) {
  const linked = visuals.filter(
    (v) =>
      (v.used_by_questions ?? []).includes(String(questionNumber)) ||
      String(v.primary_question_number) === String(questionNumber)
  );
  if (!linked.length) return null;
  return (
    <div className="mb-3 space-y-2">
      {linked.map((v) => (
        <div key={v.asset_id} className="rounded-lg overflow-hidden border border-gray-700 bg-gray-900/50">
          <img
            src={v.image_path}
            alt={`Diagram for Q${questionNumber}`}
            className="max-w-full object-contain"
          />
          <div className="px-2 py-1 text-[10px] text-gray-500">
            {v.asset_type} · {v.set_title ?? v.mapping_reason}
          </div>
        </div>
      ))}
    </div>
  );
}

// ── Main card ────────────────────────────────────────────────────────────────

export default function QuestionPreviewCard({ question, visuals = [], onChange }) {
  const [editing, setEditing] = useState(false);

  const update = (field, val) => onChange({ ...question, [field]: val });

  const updateOption = (idx, key, val) => {
    const opts = [...(question.options ?? [])];
    opts[idx] = { ...opts[idx], [key]: val };
    update("options", opts);
  };

  const correctIsNull = question.correct_answer == null;

  return (
    <div className={`rounded-xl border bg-gray-900 ${question.is_diagram_based ? "border-cyan-800/60" : "border-gray-800"} shadow-sm`}>
      {/* ── Card header ── */}
      <div className="flex items-start gap-3 px-4 pt-4 pb-3">
        <div className="flex-shrink-0 w-8 h-8 rounded-full bg-brand-800 border border-brand-600 flex items-center justify-center text-xs font-bold text-brand-300">
          {question.question_number}
        </div>
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-1.5 mb-1">
            <span className={`text-[10px] font-semibold px-1.5 py-0.5 rounded border ${sectionColour(question.section)}`}>
              {question.section}
            </span>
            <span className="text-[10px] text-gray-500 bg-gray-800 border border-gray-700 px-1.5 py-0.5 rounded">
              {question.module}
            </span>
            <span className="text-[10px] text-gray-600 bg-gray-800/50 border border-gray-700 px-1.5 py-0.5 rounded">
              {TYPE_LABELS[question.question_type] ?? question.question_type}
            </span>
            {question.is_diagram_based && (
              <span className="text-[10px] text-cyan-400 bg-cyan-900/30 border border-cyan-700 px-1.5 py-0.5 rounded">
                Diagram-based
              </span>
            )}
          </div>
        </div>
        <button
          onClick={() => setEditing((e) => !e)}
          className={`flex-shrink-0 text-[11px] px-2.5 py-1 rounded border ${
            editing
              ? "bg-brand-700 border-brand-600 text-white"
              : "bg-gray-800 border-gray-700 text-gray-400 hover:text-gray-200"
          }`}
        >
          {editing ? "Done" : "Edit"}
        </button>
      </div>

      <div className="px-4 pb-4 space-y-2">
        {/* ── Passage ── */}
        {!editing && <Paragraph text={question.paragraph} />}
        {editing && (
          <Field
            label="Passage / Paragraph (leave blank if none)"
            value={question.paragraph}
            onChange={(v) => update("paragraph", v || null)}
            multiline
          />
        )}

        {/* ── Diagram image(s) ── */}
        <DiagramImage visuals={visuals} questionNumber={question.question_number} />

        {/* ── Question stem ── */}
        {editing ? (
          <Field label="Question" value={question.question} onChange={(v) => update("question", v)} multiline />
        ) : (
          <p className="text-sm text-gray-100 leading-relaxed">{question.question}</p>
        )}

        {/* ── Options ── */}
        {question.question_type !== "TITA" && question.options?.length > 0 && (
          <div className="mt-2 space-y-1">
            {question.options.map((opt, idx) => {
              const isCorrect = String(opt.label) === String(question.correct_answer);
              return (
                <div
                  key={opt.label}
                  className={`flex items-start gap-2 rounded-lg px-3 py-2 text-sm border ${
                    isCorrect
                      ? "bg-green-900/30 border-green-700/60 text-green-300"
                      : "bg-gray-800/50 border-gray-700/50 text-gray-300"
                  }`}
                >
                  <span className="font-bold flex-shrink-0 w-4">{opt.label}.</span>
                  {editing ? (
                    <input
                      value={opt.text}
                      onChange={(e) => updateOption(idx, "text", e.target.value)}
                      className="flex-1 bg-transparent border-b border-gray-600 text-sm text-gray-100 outline-none"
                    />
                  ) : (
                    <span className="flex-1">{opt.text}</span>
                  )}
                  {isCorrect && <span className="flex-shrink-0 text-green-400 text-xs font-semibold">✓ Correct</span>}
                </div>
              );
            })}
          </div>
        )}

        {/* ── Answer row ── */}
        <div className="flex items-center gap-3 mt-3 flex-wrap">
          <span className="text-[11px] text-gray-500 uppercase tracking-wide">Answer:</span>
          {editing ? (
            <input
              value={question.correct_answer ?? ""}
              onChange={(e) => update("correct_answer", e.target.value || null)}
              placeholder={question.is_diagram_based ? "Enter manually…" : "e.g. B or 42"}
              className="bg-gray-800 border border-gray-600 rounded px-2 py-0.5 text-sm text-gray-100 w-40"
            />
          ) : correctIsNull ? (
            <span className="text-xs italic text-gray-500">
              {question.is_diagram_based ? "Requires diagram — enter manually" : "Not yet answered"}
            </span>
          ) : (
            <span className="text-sm font-semibold text-green-400 bg-green-900/30 border border-green-700/50 px-2 py-0.5 rounded">
              {question.correct_answer}
            </span>
          )}

          {editing && (
            <>
              <span className="text-[11px] text-gray-500 uppercase tracking-wide ml-2">Type:</span>
              <select
                value={question.question_type}
                onChange={(e) => update("question_type", e.target.value)}
                className="bg-gray-800 border border-gray-600 rounded px-2 py-0.5 text-xs text-gray-100"
              >
                {Object.entries(TYPE_LABELS).map(([val, label]) => (
                  <option key={val} value={val}>{label}</option>
                ))}
              </select>
              <label className="flex items-center gap-1 text-xs text-gray-400 ml-2">
                <input
                  type="checkbox"
                  checked={question.is_diagram_based}
                  onChange={(e) => update("is_diagram_based", e.target.checked)}
                  className="accent-cyan-500"
                />
                Diagram-based
              </label>
            </>
          )}
        </div>

        {/* ── Section / Module row (editable) ── */}
        {editing && (
          <div className="flex gap-3 mt-2">
            <div className="flex-1">
              <Field label="Section" value={question.section} onChange={(v) => update("section", v)} />
            </div>
            <div className="flex-1">
              <Field label="Module" value={question.module} onChange={(v) => update("module", v)} />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
