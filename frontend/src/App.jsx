import React, { useState } from "react";
import UploadBox from "./components/UploadBox.jsx";
import ResultsGrid from "./components/ResultsGrid.jsx";
import MockExamGenerator from "./components/MockExamGenerator.jsx";
import { uploadPDF, processPDF, getResults, getDownloadUrl } from "./api.js";

const STEP = { IDLE: "idle", UPLOADING: "uploading", PROCESSING: "processing", DONE: "done", ERROR: "error" };

// ── Step indicator ────────────────────────────────────────────────────────────

function StepIndicator({ step }) {
  const steps = [
    { id: "uploading",   label: "Upload"  },
    { id: "processing",  label: "Process" },
    { id: "done",        label: "Results" },
  ];
  const active = steps.findIndex((s) => s.id === step);

  return (
    <div className="flex items-center gap-0 justify-center mb-8">
      {steps.map((s, i) => (
        <React.Fragment key={s.id}>
          <div className={`flex flex-col items-center ${i <= active ? "text-brand-400" : "text-gray-600"}`}>
            <div className={`w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold border-2
              ${i < active  ? "bg-brand-600 border-brand-600 text-white" :
                i === active ? "border-brand-500 text-brand-400 bg-brand-900/40" :
                "border-gray-700 text-gray-600"}`}>
              {i < active ? "✓" : i + 1}
            </div>
            <span className="text-[10px] mt-1">{s.label}</span>
          </div>
          {i < steps.length - 1 && (
            <div className={`h-0.5 w-16 mx-1 mb-5 ${i < active ? "bg-brand-600" : "bg-gray-700"}`} />
          )}
        </React.Fragment>
      ))}
    </div>
  );
}

// ── Tab bar ───────────────────────────────────────────────────────────────────

function TabBar({ active, onChange }) {
  const tabs = [
    { id: "visuals", label: "Visual Assets",        icon: "🖼️" },
    { id: "exam",    label: "Mock Exam Generator",  icon: "🧠" },
  ];
  return (
    <div className="flex gap-1 border-b border-gray-800 mb-6">
      {tabs.map((t) => (
        <button
          key={t.id}
          onClick={() => onChange(t.id)}
          className={`flex items-center gap-1.5 px-4 py-2.5 text-sm font-medium border-b-2 -mb-px transition-colors ${
            active === t.id
              ? "border-brand-500 text-brand-300"
              : "border-transparent text-gray-500 hover:text-gray-300"
          }`}
        >
          <span>{t.icon}</span>
          <span>{t.label}</span>
        </button>
      ))}
    </div>
  );
}

// ── App ───────────────────────────────────────────────────────────────────────

export default function App() {
  const [step,           setStep]           = useState(STEP.IDLE);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [fileId,         setFileId]         = useState(null);
  const [results,        setResults]        = useState(null);
  const [error,          setError]          = useState(null);
  const [processingMsg,  setProcessingMsg]  = useState("");
  const [activeTab,      setActiveTab]      = useState("visuals");

  const handleUpload = async (file) => {
    setStep(STEP.UPLOADING);
    setError(null);
    try {
      const res = await uploadPDF(file, setUploadProgress);
      setFileId(res.data.file_id);
      await handleProcess(res.data.file_id);
    } catch (err) {
      setError(err.response?.data?.detail || err.message || "Upload failed.");
      setStep(STEP.ERROR);
    }
  };

  const handleProcess = async (id) => {
    setStep(STEP.PROCESSING);
    setProcessingMsg("Extracting text and detecting visuals…");
    try {
      await processPDF(id);
      setProcessingMsg("Generating metadata…");
      const resultRes = await getResults(id);
      setResults(resultRes.data);
      setActiveTab("visuals");
      setStep(STEP.DONE);
    } catch (err) {
      setError(err.response?.data?.detail || err.message || "Processing failed.");
      setStep(STEP.ERROR);
    }
  };

  const reset = () => {
    setStep(STEP.IDLE);
    setFileId(null);
    setResults(null);
    setError(null);
    setUploadProgress(0);
    setActiveTab("visuals");
  };

  return (
    <div className="min-h-screen bg-gray-950">
      {/* ── Header ── */}
      <header className="border-b border-gray-800 bg-gray-900/80 backdrop-blur sticky top-0 z-10">
        <div className="max-w-7xl mx-auto px-4 py-3 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-brand-600 flex items-center justify-center text-sm font-bold">QV</div>
            <span className="font-bold text-gray-100">QuestionVision</span>
            <span className="text-xs text-gray-500 hidden sm:block">Exam Visual Extractor</span>
          </div>
          <div className="flex items-center gap-3">
            {step === STEP.DONE && fileId && (
              <a href={getDownloadUrl(fileId)} download className="btn-secondary text-xs">
                Download ZIP
              </a>
            )}
            {step !== STEP.IDLE && (
              <button onClick={reset} className="btn-secondary text-xs">New PDF</button>
            )}
          </div>
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 py-10">
        {/* Step indicator */}
        {step !== STEP.IDLE && (
          <StepIndicator
            step={
              step === STEP.UPLOADING ? "uploading" :
              step === STEP.PROCESSING ? "processing" : "done"
            }
          />
        )}

        {/* IDLE */}
        {step === STEP.IDLE && (
          <div className="text-center mb-10">
            <h1 className="text-4xl font-extrabold text-gray-50 mb-3">
              Extract Visuals from Exam PDFs
            </h1>
            <p className="text-gray-400 max-w-xl mx-auto mb-8 text-sm">
              Upload a CAT, JEE, NEET or any exam paper. QuestionVision automatically detects
              charts, graphs, tables and diagrams — and maps each one to its question(s).
              Then use the AI Mock Exam Generator to extract and answer every question.
            </p>
            <UploadBox onUpload={handleUpload} uploading={false} progress={0} />
          </div>
        )}

        {/* UPLOADING */}
        {step === STEP.UPLOADING && (
          <div className="text-center py-8">
            <UploadBox onUpload={handleUpload} uploading={true} progress={uploadProgress} />
          </div>
        )}

        {/* PROCESSING */}
        {step === STEP.PROCESSING && (
          <div className="text-center py-20 space-y-4">
            <div className="inline-block w-12 h-12 border-4 border-brand-500 border-t-transparent rounded-full animate-spin" />
            <p className="text-gray-300 font-medium">{processingMsg}</p>
            <p className="text-xs text-gray-600">This may take a few minutes for large PDFs…</p>
          </div>
        )}

        {/* ERROR */}
        {step === STEP.ERROR && (
          <div className="max-w-lg mx-auto text-center py-16">
            <div className="text-5xl mb-4">⚠️</div>
            <h2 className="text-lg font-semibold text-red-400 mb-2">Something went wrong</h2>
            <p className="text-sm text-gray-400 mb-6 bg-gray-900 border border-gray-800 rounded-lg p-3">{error}</p>
            <button onClick={reset} className="btn-primary">Try again</button>
          </div>
        )}

        {/* DONE — tabbed results */}
        {step === STEP.DONE && results && (
          <>
            <TabBar active={activeTab} onChange={setActiveTab} />

            {activeTab === "visuals" && (
              <ResultsGrid results={results} fileId={fileId} />
            )}

            {activeTab === "exam" && (
              <MockExamGenerator
                fileId={fileId}
                visuals={results.visuals ?? []}
                onResultsUpdate={setResults}
              />
            )}
          </>
        )}
      </main>

      <footer className="border-t border-gray-800 py-4 text-center text-xs text-gray-600 mt-10">
        QuestionVision — Exam Visual Extraction Engine
      </footer>
    </div>
  );
}
