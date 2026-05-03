import React, { useCallback, useState } from "react";

const ICON_CLOUD = (
  <svg className="w-12 h-12 mx-auto mb-3 text-brand-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5}
      d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
  </svg>
);

export default function UploadBox({ onUpload, uploading, progress }) {
  const [dragging, setDragging] = useState(false);
  const [file, setFile] = useState(null);

  const handleFile = useCallback((f) => {
    if (!f || f.type !== "application/pdf") return;
    setFile(f);
  }, []);

  const onDrop = useCallback(
    (e) => {
      e.preventDefault();
      setDragging(false);
      const f = e.dataTransfer.files[0];
      handleFile(f);
    },
    [handleFile]
  );

  const onInputChange = (e) => handleFile(e.target.files[0]);

  const handleSubmit = () => {
    if (file && !uploading) onUpload(file);
  };

  return (
    <div className="max-w-xl mx-auto">
      <div
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`border-2 border-dashed rounded-2xl p-10 text-center transition-colors cursor-pointer
          ${dragging ? "border-brand-500 bg-brand-900/20" : "border-gray-700 hover:border-gray-500"}
        `}
        onClick={() => document.getElementById("pdf-input").click()}
      >
        {ICON_CLOUD}
        <p className="text-gray-300 text-sm font-medium">
          {file ? file.name : "Drop your exam PDF here, or click to browse"}
        </p>
        {file && (
          <p className="text-gray-500 text-xs mt-1">
            {(file.size / 1024 / 1024).toFixed(2)} MB
          </p>
        )}
        <input
          id="pdf-input"
          type="file"
          accept="application/pdf"
          className="hidden"
          onChange={onInputChange}
        />
      </div>

      {uploading && (
        <div className="mt-4">
          <div className="flex justify-between text-xs text-gray-400 mb-1">
            <span>Uploading…</span>
            <span>{progress}%</span>
          </div>
          <div className="h-1.5 bg-gray-800 rounded-full overflow-hidden">
            <div
              className="h-full bg-brand-500 transition-all duration-300"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>
      )}

      <button
        className="btn-primary w-full mt-4"
        disabled={!file || uploading}
        onClick={handleSubmit}
      >
        {uploading ? "Uploading…" : "Upload PDF"}
      </button>
    </div>
  );
}
