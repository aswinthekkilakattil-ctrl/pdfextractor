import React, { useState } from "react";

const TYPE_BADGE = {
  bar_chart: "bg-blue-900/60 text-blue-300",
  pie_chart: "bg-purple-900/60 text-purple-300",
  line_graph: "bg-green-900/60 text-green-300",
  table: "bg-yellow-900/60 text-yellow-300",
  geometry_diagram: "bg-orange-900/60 text-orange-300",
  circuit_diagram: "bg-red-900/60 text-red-300",
  chemical_diagram: "bg-pink-900/60 text-pink-300",
  figure: "bg-gray-700 text-gray-300",
  unknown: "bg-gray-800 text-gray-500",
};

export default function AssetCard({ asset, onClick }) {
  const [imgError, setImgError] = useState(false);
  const linkedCount = asset.used_by_questions?.length || 0;
  const badgeClass = TYPE_BADGE[asset.asset_type] || TYPE_BADGE.unknown;
  const confidence = Math.round((asset.confidence || 0) * 100);

  return (
    <div
      onClick={() => onClick(asset)}
      className="card cursor-pointer hover:border-gray-600 transition-all hover:shadow-lg hover:shadow-brand-900/20 group"
    >
      {/* Image preview */}
      <div className="relative bg-gray-800 h-44 flex items-center justify-center overflow-hidden">
        {!imgError ? (
          <img
            src={asset.image_path}
            alt={asset.asset_id}
            className="w-full h-full object-contain group-hover:scale-105 transition-transform duration-300"
            onError={() => setImgError(true)}
          />
        ) : (
          <div className="text-gray-600 text-xs text-center">
            <div className="text-3xl mb-1">🖼</div>
            Image unavailable
          </div>
        )}
        {/* Page badge */}
        <span className="absolute top-2 left-2 badge bg-black/70 text-gray-300 text-[10px]">
          Page {asset.page_number}
        </span>
        {/* Confidence */}
        <span className={`absolute top-2 right-2 badge text-[10px]
          ${confidence >= 85 ? "bg-green-900/80 text-green-300" :
            confidence >= 65 ? "bg-yellow-900/80 text-yellow-300" : "bg-red-900/80 text-red-300"}`}>
          {confidence}%
        </span>
      </div>

      {/* Info section */}
      <div className="p-3 space-y-2">
        {/* Type */}
        <span className={`badge text-[10px] ${badgeClass}`}>
          {asset.asset_type?.replace(/_/g, " ")}
        </span>

        {/* Set title */}
        {asset.set_title && (
          <p className="text-xs text-gray-400 truncate" title={asset.set_title}>
            {asset.set_title}
          </p>
        )}

        {/* Used by questions */}
        {linkedCount > 0 ? (
          <div>
            <p className="text-[10px] text-gray-600 mb-1">Used by</p>
            <div className="flex flex-wrap gap-1">
              {asset.used_by_questions.slice(0, 6).map((q) => (
                <span key={q} className="badge bg-brand-900/50 border border-brand-800 text-brand-300 text-[10px]">
                  Q{q}
                </span>
              ))}
              {linkedCount > 6 && (
                <span className="badge bg-gray-800 text-gray-400 text-[10px]">+{linkedCount - 6}</span>
              )}
            </div>
          </div>
        ) : (
          <p className="text-[10px] text-gray-600">No questions linked</p>
        )}

        {/* Metadata summary */}
        {asset.metadata?.possible_subject && (
          <p className="text-[10px] text-gray-500">{asset.metadata.possible_subject} · {asset.metadata.possible_topic}</p>
        )}
      </div>
    </div>
  );
}
