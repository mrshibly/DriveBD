import React from 'react';
import { Hammer } from 'lucide-react';
import type { TranslationDict } from '../i18n/strings';
import type { BuildOptionsPayload } from '../lib/api';
import { validateMapName } from '../lib/geometry';

interface BuildOptionsProps {
  t: TranslationDict;
  mapName: string;
  options: BuildOptionsPayload;
  canSubmit: boolean;
  isSignedIn: boolean;
  geometryValid: boolean;
  submitting: boolean;
  submitError: string | null;
  onMapNameChange: (name: string) => void;
  onOptionsChange: (options: BuildOptionsPayload) => void;
  onSubmit: () => void;
}

const OPTION_KEYS: Array<{ key: keyof BuildOptionsPayload; labelKey: keyof TranslationDict }> = [
  { key: 'buildings', labelKey: 'optBuildings' },
  { key: 'trees', labelKey: 'optTrees' },
  { key: 'guardrails', labelKey: 'optGuardrails' },
  { key: 'street_lights', labelKey: 'optStreetLights' },
  { key: 'utility_poles', labelKey: 'optUtilityPoles' },
  { key: 'road_markings', labelKey: 'optRoadMarkings' },
];

export const BuildOptions: React.FC<BuildOptionsProps> = ({
  t,
  mapName,
  options,
  canSubmit,
  isSignedIn,
  geometryValid,
  submitting,
  submitError,
  onMapNameChange,
  onOptionsChange,
  onSubmit,
}) => {
  const nameValid = mapName.length === 0 || validateMapName(mapName);

  const toggleOption = (key: keyof BuildOptionsPayload) => {
    onOptionsChange({
      ...options,
      [key]: !options[key],
    });
  };

  return (
    <section className="card">
      <h2 className="section-title">{t.buildOptionsTitle}</h2>

      <div className="form-group">
        <label htmlFor="map-name-input" className="form-label">
          {t.mapNameLabel}
        </label>
        <input
          id="map-name-input"
          type="text"
          className={`input ${!nameValid ? 'input-invalid' : ''}`}
          placeholder={t.mapNamePlaceholder}
          value={mapName}
          onChange={(e) => onMapNameChange(e.target.value)}
          maxLength={40}
        />
        <small className={`helper-text ${!nameValid ? 'text-danger' : ''}`}>
          {!nameValid ? t.mapNameInvalid : t.mapNameRule}
        </small>
      </div>

      <div className="toggles-grid">
        {OPTION_KEYS.map(({ key, labelKey }) => (
          <label key={key} className="toggle-item">
            <input
              type="checkbox"
              checked={options[key]}
              onChange={() => toggleOption(key)}
            />
            <span>{t[labelKey]}</span>
          </label>
        ))}
      </div>

      <div className="meta-selectors">
        <div className="form-group">
          <span className="form-label">{t.terrainSourceLabel}</span>
          <div className="pill-static">{t.terrainCopernicus}</div>
        </div>

        <div className="form-group">
          <span className="form-label">{t.gameTargetLabel}</span>
          <div className="game-targets">
            <span className="pill-active">{t.gameBeamng}</span>
            <span className="pill-disabled" aria-disabled="true">
              {t.gameAssetto}
            </span>
          </div>
        </div>
      </div>

      {!isSignedIn && <p className="notice-text">{t.signInRequiredToBuild}</p>}
      {isSignedIn && !geometryValid && <p className="notice-text">{t.geometryRequired}</p>}
      {submitError && <p className="inline-error">{submitError}</p>}

      <button
        type="button"
        className="btn btn-primary btn-block"
        onClick={onSubmit}
        disabled={!canSubmit || submitting}
      >
        <Hammer size={16} />
        <span>{submitting ? t.submitting : t.submitBuild}</span>
      </button>
    </section>
  );
};
