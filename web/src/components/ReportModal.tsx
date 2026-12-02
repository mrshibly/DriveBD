import React, { useState } from 'react';
import { X, Send } from 'lucide-react';
import type { TranslationDict } from '../i18n/strings';
import { submitReport, type ReportCategory } from '../lib/api';
import { LIMITS } from '../lib/geometry';

interface ReportModalProps {
  t: TranslationDict;
  jobId: string | null;
  isOpen: boolean;
  onClose: () => void;
}

export const ReportModal: React.FC<ReportModalProps> = ({ t, jobId, isOpen, onClose }) => {
  const [category, setCategory] = useState<ReportCategory>('roads');
  const [description, setDescription] = useState('');
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);

  if (!isOpen) return null;

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(e.target.files ?? []).slice(0, LIMITS.MAX_REPORT_SCREENSHOTS);
    setFiles(selected);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!description.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await submitReport({
        job_id: jobId ?? undefined,
        category,
        description: description.trim(),
        files,
      });
      setSuccess(true);
      setDescription('');
      setFiles([]);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to submit report');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="report-title">
      <div className="modal-card">
        <div className="modal-header">
          <h2 id="report-title" className="section-title">
            {t.reportTitle}
          </h2>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose} aria-label={t.reportCancel}>
            <X size={16} />
          </button>
        </div>

        {success ? (
          <div className="modal-body">
            <p className="inline-info">{t.reportSuccess}</p>
            <button type="button" className="btn btn-primary" onClick={onClose}>
              {t.reportCancel}
            </button>
          </div>
        ) : (
          <form className="modal-body" onSubmit={handleSubmit}>
            <div className="form-group">
              <label htmlFor="report-category" className="form-label">
                {t.reportCategory}
              </label>
              <select
                id="report-category"
                className="input"
                value={category}
                onChange={(e) => setCategory(e.target.value as ReportCategory)}
              >
                <option value="roads">{t.catRoads}</option>
                <option value="terrain">{t.catTerrain}</option>
                <option value="buildings">{t.catBuildings}</option>
                <option value="wont_load">{t.catWontLoad}</option>
                <option value="other">{t.catOther}</option>
              </select>
            </div>

            <div className="form-group">
              <label htmlFor="report-desc" className="form-label">
                {t.reportDescription}
              </label>
              <textarea
                id="report-desc"
                className="input"
                rows={4}
                placeholder={t.reportDescriptionPlaceholder}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                required
              />
            </div>

            <div className="form-group">
              <label htmlFor="report-files" className="form-label">
                {t.reportScreenshots}
              </label>
              <input
                id="report-files"
                type="file"
                accept="image/*"
                multiple
                onChange={handleFileChange}
              />
              {files.length > 0 && (
                <small className="helper-text">{files.map((f) => f.name).join(', ')}</small>
              )}
            </div>

            {error && <p className="inline-error">{error}</p>}

            <div className="modal-footer">
              <button type="button" className="btn btn-secondary" onClick={onClose}>
                {t.reportCancel}
              </button>
              <button type="submit" className="btn btn-primary" disabled={busy}>
                <Send size={14} />
                <span>{t.reportSubmit}</span>
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
