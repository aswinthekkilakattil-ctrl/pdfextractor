import axios from "axios";

const api = axios.create({ baseURL: "/api" });

export const uploadPDF = (file, onProgress) => {
  const form = new FormData();
  form.append("file", file);
  return api.post("/upload", form, {
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress: (e) => onProgress && onProgress(Math.round((e.loaded * 100) / e.total)),
  });
};

export const processPDF = (fileId) => api.post(`/process/${fileId}`);

export const getResults = (fileId) => api.get(`/results/${fileId}`);

export const getDownloadUrl = (fileId) => `/api/download/${fileId}`;

export const getAssetUrl = (imagePath) => imagePath;

// ── Mock Exam Generator ───────────────────────────────────────────────────────

/** Trigger AI question parsing for an already-uploaded PDF.
 *  provider: "openrouter" | "deepseek"  (default: "openrouter")
 */
export const parseQuestions = (fileId, provider = "openrouter") =>
  api.post(`/parse-questions/${fileId}?provider=${provider}`);

/** Fetch the saved parsed-questions JSON array. */
export const getParsedQuestions = (fileId) => api.get(`/parsed-questions/${fileId}`);

/** Persist edited questions back to the server. */
export const saveParsedQuestions = (fileId, questions) =>
  api.put(`/parsed-questions/${fileId}`, { questions });
