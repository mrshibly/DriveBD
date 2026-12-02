import React from 'react';
import { Download, RefreshCw, Trash2, Flag, FolderOpen } from 'lucide-react';
import type { TranslationDict } from '../i18n/strings';
import type { Job, JobStatus } from '../lib/api';

interface JobStatusListProps {
  t: TranslationDict;
  jobs: Job[];
  isSignedIn: boolean;
  loading: boolean;
  onRefresh: () => void;
  onDownload: (job: Job) => void;
  onDelete: (jobId: string) => void;
  onReport: (jobId: string) => void;
}

function formatBytes(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return '—';
  const mb = bytes / (1024 * 1024);
  if (mb >= 1) return `${mb.toFixed(1)} MB`;
  return `${Math.round(bytes / 1024)} KB`;
}

function statusLabel(t: TranslationDict, status: JobStatus): string {
  switch (status) {
    case 'queued':
      return t.statusQueued;
    case 'running':
      return t.statusRunning;
    case 'retrying':
      return t.statusRetrying;
    case 'completed':
      return t.statusCompleted;
    case 'failed':
      return t.statusFailed;
  }
}

export const JobStatusList: React.FC<JobStatusListProps> = ({
  t,
  jobs,
  isSignedIn,
  loading,
  onRefresh,
  onDownload,
  onDelete,
  onReport,
}) => {
  return (
    <section className="card">
      <div className="jobs-header">
        <h2 className="section-title">{t.jobsTitle}</h2>
        {isSignedIn && (
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={onRefresh}
            disabled={loading}
          >
            <RefreshCw size={14} className={loading ? 'spin' : ''} />
            <span>{t.refreshJobs}</span>
          </button>
        )}
      </div>

      {!isSignedIn ? (
        <p className="helper-text">{t.jobsSignInPrompt}</p>
      ) : jobs.length === 0 ? (
        <p className="helper-text">{t.jobsEmpty}</p>
      ) : (
        <div className="jobs-list">
          {jobs.map((job) => (
            <article key={job.id} className="job-card">
              <div className="job-top">
                <div>
                  <strong className="job-name">{job.map_name}</strong>
                  <span className="job-meta">
                    {job.mode.toUpperCase()} • {job.progress_step} • {formatBytes(job.zip_size_bytes)}
                  </span>
                </div>
                <span className={`badge badge-status-${job.status}`}>
                  {statusLabel(t, job.status)}
                </span>
              </div>

              {job.error_message && <p className="inline-error">{job.error_message}</p>}

              <div className="job-actions">
                {job.status === 'completed' && (
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => onDownload(job)}
                  >
                    <Download size={14} />
                    <span>{t.downloadZip}</span>
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => onReport(job.id)}
                >
                  <Flag size={14} />
                  <span>{t.reportProblem}</span>
                </button>
                <button
                  type="button"
                  className="btn btn-danger btn-sm"
                  onClick={() => onDelete(job.id)}
                >
                  <Trash2 size={14} />
                  <span>{t.deleteMap}</span>
                </button>
              </div>
            </article>
          ))}
        </div>
      )}

      <div className="install-guide">
        <FolderOpen size={15} />
        <div>
          <strong>{t.installGuideTitle}</strong>{' '}
          <span>{t.installGuideText}</span>
        </div>
      </div>
    </section>
  );
};
