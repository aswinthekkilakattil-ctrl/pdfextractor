import React from "react";

const TYPES = [
  { value: "all", label: "All" },
  { value: "bar_chart", label: "Bar Chart" },
  { value: "pie_chart", label: "Pie Chart" },
  { value: "line_graph", label: "Line Graph" },
  { value: "table", label: "Table" },
  { value: "geometry_diagram", label: "Diagram" },
  { value: "figure", label: "Figure" },
];

export default function Filters({ activeType, onTypeChange, searchQ, onSearchChange }) {
  return (
    <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center justify-between">
      {/* Type filter pills */}
      <div className="flex flex-wrap gap-2">
        {TYPES.map((t) => (
          <button
            key={t.value}
            onClick={() => onTypeChange(t.value)}
            className={`px-3 py-1 rounded-full text-xs font-semibold border transition-colors
              ${activeType === t.value
                ? "bg-brand-600 border-brand-600 text-white"
                : "bg-gray-800 border-gray-700 text-gray-400 hover:border-gray-500"
              }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {/* Question search */}
      <div className="relative">
        <input
          type="text"
          value={searchQ}
          onChange={(e) => onSearchChange(e.target.value)}
          placeholder="Search by Q number…"
          className="bg-gray-800 border border-gray-700 rounded-lg px-3 py-1.5 text-sm text-gray-200
                     placeholder-gray-500 focus:outline-none focus:border-brand-500 w-48"
        />
        {searchQ && (
          <button
            onClick={() => onSearchChange("")}
            className="absolute right-2 top-1/2 -translate-y-1/2 text-gray-500 hover:text-gray-300 text-xs"
          >
            ✕
          </button>
        )}
      </div>
    </div>
  );
}
