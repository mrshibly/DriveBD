import React, { useState } from 'react';
import { LogIn, LogOut, Trash2, Mail, KeyRound } from 'lucide-react';
import type { TranslationDict } from '../i18n/strings';
import {
  deleteMe,
  googleSignIn,
  requestMagicLink,
  setStoredToken,
  verifyMagicLink,
  type User,
} from '../lib/api';

interface AuthBarProps {
  t: TranslationDict;
  user: User | null;
  onAuthChange: (user: User | null) => void;
}

export const AuthBar: React.FC<AuthBarProps> = ({ t, user, onAuthChange }) => {
  const [email, setEmail] = useState('');
  const [token, setToken] = useState('');
  const [awaitingToken, setAwaitingToken] = useState(false);
  const [busy, setBusy] = useState(false);
  const [info, setInfo] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleRequestMagicLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!email.trim()) return;
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      const res = await requestMagicLink(email.trim());
      setAwaitingToken(true);
      setInfo(t.magicLinkSent);
      if (res.dev_token) {
        setToken(res.dev_token);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to send magic link');
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!token.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await verifyMagicLink(token.trim());
      onAuthChange(res.user);
      setAwaitingToken(false);
      setToken('');
      setInfo(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed');
    } finally {
      setBusy(false);
    }
  };

  const handleGooglePlaceholder = async () => {
    const clientId = (import.meta as unknown as { env?: Record<string, string | undefined> }).env
      ?.VITE_GOOGLE_CLIENT_ID;
    if (!clientId) {
      setInfo(t.googlePlaceholderNotice);
      return;
    }
    const idToken = window.prompt('Google ID Token');
    if (!idToken) return;
    setBusy(true);
    setError(null);
    try {
      const res = await googleSignIn(idToken);
      onAuthChange(res.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Google Sign-In failed');
    } finally {
      setBusy(false);
    }
  };

  const handleSignOut = () => {
    setStoredToken(null);
    onAuthChange(null);
  };

  const handleDeleteAccount = async () => {
    if (!window.confirm(t.deleteAccountConfirm)) return;
    setBusy(true);
    setError(null);
    try {
      await deleteMe();
      onAuthChange(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete account');
    } finally {
      setBusy(false);
    }
  };

  if (user) {
    return (
      <div className="auth-bar auth-bar--signed-in">
        <span className="auth-user">
          <Mail size={15} />
          <span>
            {t.signedInAs} <strong>{user.email}</strong>
          </span>
        </span>
        <div className="auth-actions">
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleSignOut}>
            <LogOut size={14} />
            <span>{t.signOut}</span>
          </button>
          <button
            type="button"
            className="btn btn-danger btn-sm"
            onClick={handleDeleteAccount}
            disabled={busy}
          >
            <Trash2 size={14} />
            <span>{t.deleteAccount}</span>
          </button>
        </div>
        {error && <span className="inline-error">{error}</span>}
      </div>
    );
  }

  return (
    <div className="auth-bar">
      <form className="auth-form" onSubmit={handleRequestMagicLink}>
        <input
          type="email"
          className="input input-sm"
          placeholder={t.signInEmailPlaceholder}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
          aria-label={t.signInEmailPlaceholder}
        />
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
          <LogIn size={14} />
          <span>{t.sendMagicLink}</span>
        </button>
        <button
          type="button"
          className="btn btn-secondary btn-sm"
          onClick={handleGooglePlaceholder}
          disabled={busy}
        >
          <span>{t.googleSignIn}</span>
        </button>
      </form>

      {awaitingToken && (
        <form className="auth-form" onSubmit={handleVerify}>
          <input
            type="text"
            className="input input-sm"
            placeholder={t.verifyTokenPlaceholder}
            value={token}
            onChange={(e) => setToken(e.target.value)}
            required
            aria-label={t.verifyTokenPlaceholder}
          />
          <button type="submit" className="btn btn-success btn-sm" disabled={busy}>
            <KeyRound size={14} />
            <span>{t.verifyButton}</span>
          </button>
        </form>
      )}

      {info && <span className="inline-info">{info}</span>}
      {error && <span className="inline-error">{error}</span>}
    </div>
  );
};
