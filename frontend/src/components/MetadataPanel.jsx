import React from "react";

const TYPE_COLORS = {
  bar_chart: "bg-blue-900/40 text-blue-300 border-blue-800",
  pie_chart: "bg-purple-900/40 text-purple-300 border-purple-800",
  line_graph: "bg-green-900/40 text-green-300 border-green-800",
  table: "bg-yellow-900/40 text-yellow-300 border-yellow-800",
  geometry_diagram: "bg-orange-900/40 text-orange-300 border-orange-800",
  circuit_diagram: "bg-red-900/40 text-red-300 border-red-800",
  chemical_diagram: "bg-pink-900/40 text-pink-300 border-pink-800",
  figure: "bg-gray-800 text-gray-300 border-gray-700",
  unknown: "bg-gray-800 text-gray-400 border-gray-700",
};

function ConfidenceDot({ value }) {
  const pct = Math.round(value * 100);
  const color = pct >= 85 ? "bg-green-500" : pct >= 65 ? "bg-yellow-500" : "bg-red-500";
  return (
    <span className="flex items-center gap-1.5 text-xs text-gray-400">
      <span className={`w-2 h-2 rounded-full ${color}`} />
      {pct}% confidence
    </span>
  );
}

export default function MetadataPanel({ asset }) {
  if (!asset) return null;
  const { metadata, asset_type } = asset;
  const colorClass = TYPE_COLORS[asset_type] || TYPE_COLORS.unknown;

  return (
    <div className="space-y-3 text-sm">
      {/* Type badge */}
      <div className="flex items-center gap-2 flex-wrap">
        <span className={`badge border ${colorClass}`}>{asset_type?.replace(/_/g, " ")}</span>
        <ConfidenceDot value={asset.confidence} />
      </div>

      {/* Subject / Topic */}
      {(metadata.possible_subject || metadata.possible_topic) && (
        <div className="flex gap-4 text-xs text-gray-400">
          {metadata.possible_subject && (
            <span><span className="text-gray-500">Subject:</span> {metadata.possible_subject}</span>
          )}
          {metadata.possible_topic && (
            <span><span className="text-gray-500">Topic:</span> {metadata.possible_topic}</span>
          )}
        </div>
      )}

      {/* Contains */}
      {metadata.contains?.length > 0 && (
        <div>
          <p className="text-xs text-gray-500 mb-1">Contains</p>
          <div className="flex flex-wrap gap-1.5">
            {metadata.contains.map((c) => (
              <span key={c} className="badge bg-gray-800 border border-gray-700 text-gray-300">{c}</span>
            ))}
          </div>
        </div>
      )}

      {/* Labels */}
      {metadata.labels_detected?.length > 0 && (
        <div>
          <p className="text-xs text-gray-500 mb-1">Detected labels</p>
          <div className="flex flex-wrap gap-1.5">
            {metadata.labels_detected.slice(0, 10).map((l) => (
              <span key={l} className="badge bg-gray-800 border border-gray-700 text-gray-300 font-mono">{l}</span>
            ))}
          </div>
        </div>
      )}

      {/* Complexity */}
      <div className="flex gap-4 text-xs">
        <span className="text-gray-500">Complexity:</span>
        <span className={
          metadata.complexity_level === "high" ? "text-red-400" :
          metadata.complexity_level === "medium" ? "text-yellow-400" : "text-green-400"
        }>{metadata.complexity_level}</span>
        <span className="text-gray-500">Dependency:</span>
        <span className="text-gray-300">{metadata.question_dependency?.replace(/_/g, " ")}</span>
      </div>

      {/* OCR text */}
      {metadata.text_inside_image && (
        <div>
          <p className="text-xs text-gray-500 mb-1">Text inside image (OCR)</p>
          <p className="text-xs text-gray-400 bg-gray-800 rounded p-2 line-clamp-3 font-mono">
            {metadata.text_inside_image}
          </p>
        </div>
      )}
    </div>
  );
}
