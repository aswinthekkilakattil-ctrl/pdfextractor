import React, { useState, useEffect } from "react";
import MetadataPanel from "./MetadataPanel.jsx";
import QuestionPanel from "./QuestionPanel.jsx";

export default function DetailModal({ asset, allQuestions, onClose }) {
  const [tab, setTab] = useState("questions");

  useEffect(() => {
    const handler = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm p-4"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className="bg-gray-900 border border-gray-700 rounded-2xl shadow-2xl w-full max-w-4xl max-h-[90vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="flex items-start justify-between p-4 border-b border-gray-800">
          <div>
            <p className="text-xs text-gray-500 font-mono">{asset.asset_id}</p>
            <h2 className="text-base font-semibold text-gray-100 mt-0.5">
              {asset.asset_type?.replace(/_/g, " ")} — Page {asset.page_number}
            </h2>
            {asset.set_title && (
              <p className="text-sm text-brand-400 mt-0.5">{asset.set_title}</p>
            )}
          </div>
          <button onClick={onClose} className="text-gray-500 hover:text-gray-200 text-xl leading-none p-1">✕</button>
        </div>

        <div className="flex flex-1 overflow-hidden">
          {/* Left: image */}
          <div className="w-1/2 bg-gray-800 flex items-center justify-center p-4 border-r border-gray-800">
            <img
              src={asset.image_path}
              alt={asset.asset_id}
              className="max-w-full max-h-full object-contain rounded"
            />
          </div>

          {/* Right: tabs */}
          <div className="w-1/2 flex flex-col overflow-hidden">
            {/* Tabs */}
            <div className="flex border-b border-gray-800">
              {["questions", "metadata"].map((t) => (
                <button
                  key={t}
                  onClick={() => setTab(t)}
                  className={`flex-1 py-2.5 text-xs font-semibold uppercase tracking-wide transition-colors
                    ${tab === t ? "border-b-2 border-brand-500 text-brand-400" : "text-gray-500 hover:text-gray-300"}`}
                >
                  {t}
                </button>
              ))}
            </div>

            <div className="flex-1 overflow-y-auto p-4">
              {tab === "questions" ? (
                <QuestionPanel asset={asset} questions={allQuestions} />
              ) : (
                <MetadataPanel asset={asset} />
              )}
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between p-3 border-t border-gray-800 bg-gray-900">
          <p className="text-xs text-gray-600 font-mono">{asset.image_path}</p>
          <a
            href={asset.image_path}
            download
            className="btn-secondary text-xs"
            onClick={(e) => e.stopPropagation()}
          >
            Download Image
          </a>
        </div>
      </div>
    </div>
  );
}
