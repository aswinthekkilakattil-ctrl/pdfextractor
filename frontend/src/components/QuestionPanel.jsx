import React from "react";

export default function QuestionPanel({ asset, questions }) {
  if (!asset) return null;

  const linked = asset.used_by_questions || [];
  const range = asset.question_range;

  const linkedDetails = questions.filter((q) => linked.includes(q.question_number));

  return (
    <div className="space-y-4 text-sm">
      {/* Mapping explanation */}
      <div className="bg-gray-800 rounded-lg p-3 border border-gray-700">
        <p className="text-xs text-gray-500 mb-1 font-semibold uppercase tracking-wide">Mapping Explanation</p>
        <p className="text-gray-300">{asset.mapping_reason || "No mapping determined."}</p>
        {asset.confidence != null && (
          <p className="text-xs text-gray-500 mt-1">Confidence: {Math.round(asset.confidence * 100)}%</p>
        )}
      </div>

      {/* Set title */}
      {asset.set_title && (
        <div>
          <p className="text-xs text-gray-500 mb-1">Set Title</p>
          <p className="text-gray-200 font-medium">{asset.set_title}</p>
        </div>
      )}

      {/* Question range */}
      {range && (
        <div className="flex items-center gap-2">
          <span className="badge bg-blue-900/40 border border-blue-800 text-blue-300">
            Q{range.start} – Q{range.end}
          </span>
          <span className="text-xs text-gray-500">({range.end - range.start + 1} questions)</span>
        </div>
      )}

      {/* Instruction text */}
      {asset.instruction_text && (
        <div>
          <p className="text-xs text-gray-500 mb-1">Instruction / Context</p>
          <p className="text-gray-400 text-xs bg-gray-800 rounded p-2 border border-gray-700">
            {asset.instruction_text}
          </p>
        </div>
      )}

      {/* Linked questions list */}
      <div>
        <p className="text-xs text-gray-500 mb-2">
          Linked Questions ({linked.length})
        </p>
        {linked.length === 0 ? (
          <p className="text-xs text-gray-600">No questions linked.</p>
        ) : (
          <div className="space-y-2">
            {/* If we have question details */}
            {linkedDetails.length > 0
              ? linkedDetails.map((q) => (
                  <div
                    key={q.question_number}
                    className="bg-gray-800 rounded p-2.5 border border-gray-700"
                  >
                    <p className="text-xs font-bold text-brand-400 mb-0.5">Q{q.question_number}</p>
                    <p className="text-xs text-gray-400 line-clamp-2">{q.text_preview}</p>
                  </div>
                ))
              : linked.map((qnum) => (
                  <span
                    key={qnum}
                    className="badge bg-gray-800 border border-gray-700 text-gray-300 mr-1.5"
                  >
                    Q{qnum}
                  </span>
                ))}
          </div>
        )}
      </div>
    </div>
  );
}
