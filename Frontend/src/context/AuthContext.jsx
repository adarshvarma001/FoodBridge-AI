import React, { createContext, useContext, useEffect, useState } from 'react';
import {
  apiClient, endSession, getSessionVersion, loadRefreshToken, refreshAccessToken,
  sessionChanged, startSession, subscribeToSessionEnd,
} from '../services/apiClient';
import { getCurrentUser, signIn } from '../services/authService';

const AuthContext = createContext();

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [restoring, setRestoring] = useState(true);
  const [sessionError, setSessionError] = useState(null);

  useEffect(() => {
    try {
      localStorage.removeItem('auth_user');
    } catch {
      // Storage may be blocked by browser settings.
    }

    let active = true;
    const unsubscribe = subscribeToSessionEnd(error => {
      setUser(null);
      setSessionError(error?.status === 401 ? sessionChanged() : error);
    });

    async function restore() {
      const version = getSessionVersion();
      try {
        if (!loadRefreshToken()) return;
        await refreshAccessToken();
        if (!active || version !== getSessionVersion()) return;
        const identity = await getCurrentUser();
        if (active && version === getSessionVersion()) setUser(identity);
      } catch (error) {
        if (active && version === getSessionVersion()) endSession(error);
      } finally {
        if (active) setRestoring(false);
      }
    }

    void restore();
    return () => {
      active = false;
      unsubscribe();
    };
  }, []);

  async function login(email, password) {
    const version = getSessionVersion();
    setSessionError(null);
    const tokens = await signIn(email, password);
    if (version !== getSessionVersion()) throw sessionChanged();
    startSession(tokens);
    setUser(tokens.user);
    return tokens.user;
  }

  async function updateAccount(changes) {
    const version = getSessionVersion();
    const account = await apiClient.patch('/users/me', changes);
    if (version !== getSessionVersion()) throw sessionChanged();
    setUser(account);
    return account;
  }

  return (
    <AuthContext.Provider value={{ user, restoring, sessionError, login, updateAccount, logout: () => endSession() }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used within an AuthProvider');
  return context;
}
