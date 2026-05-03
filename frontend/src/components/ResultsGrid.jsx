import React, { useState } from "react";
import AssetCard from "./AssetCard.jsx";
import Filters from "./Filters.jsx";
import DetailModal from "./DetailModal.jsx";

export default function ResultsGrid({ results, fileId }) {
  const [activeType, setActiveType] = useState("all");
  const [searchQ, setSearchQ] = useState("");
  const [selectedAsset, setSelectedAsset] = useState(null);

  const visuals = results?.visuals || [];

  const filtered = visuals.filter((v) => {
    const typeMatch = activeType === "all" || v.asset_type === activeType;
    const qMatch =
      !searchQ ||
      v.used_by_questions?.some((q) => q.includes(searchQ)) ||
      v.primary_question_number?.includes(searchQ);
    return typeMatch && qMatch;
  });

  const stats = {
    total: visuals.length,
    pages: results?.total_pages,
    questions: results?.total_questions,
  };

  return (
    <div className="space-y-6">
      {/* Stats bar */}
      <div className="flex flex-wrap gap-4 text-sm">
        {[
          ["Visuals extracted", stats.total],
          ["Pages", stats.pages],
          ["Questions detected", stats.questions],
        ].map(([label, val]) => (
          <div key={label} className="bg-gray-900 border border-gray-800 rounded-lg px-4 py-2">
            <p className="text-2xl font-bold text-brand-400">{val}</p>
            <p className="text-xs text-gray-500">{label}</p>
          </div>
        ))}
      </div>

      {/* Filters */}
      <Filters
        activeType={activeType}
        onTypeChange={setActiveType}
        searchQ={searchQ}
        onSearchChange={setSearchQ}
      />

      {/* Count */}
      <p className="text-xs text-gray-500">
        Showing {filtered.length} of {visuals.length} visuals
        {searchQ && ` for "Q${searchQ}"`}
      </p>

      {/* Grid */}
      {filtered.length === 0 ? (
        <div className="text-center py-20 text-gray-600">
          <p className="text-4xl mb-3">🔍</p>
          <p>No visuals match your filter.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {filtered.map((asset) => (
            <AssetCard key={asset.asset_id} asset={asset} onClick={setSelectedAsset} />
          ))}
        </div>
      )}

      {/* Detail modal */}
      {selectedAsset && (
        <DetailModal
          asset={selectedAsset}
          allQuestions={results?.questions || []}
          onClose={() => setSelectedAsset(null)}
        />
      )}
    </div>
  );
}
