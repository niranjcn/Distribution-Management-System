import { useState, useEffect, useCallback, useRef } from 'react';

let _deferredPrompt = null;
const _installListeners = new Set();

const notifyInstallState = () => {
  const isInstallable = Boolean(_deferredPrompt);
  _installListeners.forEach((listener) => listener(isInstallable));
};

if (typeof window !== 'undefined') {
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault();
    _deferredPrompt = event;
    notifyInstallState();
  });

  window.addEventListener('appinstalled', () => {
    _deferredPrompt = null;
    notifyInstallState();
  });
}

export function usePWA() {
  const [installable, setInstallable] = useState(() => Boolean(_deferredPrompt));
  const [installed, setInstalled] = useState(false);
  const [updateAvailable, setUpdateAvailable] = useState(false);
  const [registrationError, setRegistrationError] = useState(null);
  const waitingSwRef = useRef(null);

  const promptInstall = useCallback(async () => {
    const promptEvent = _deferredPrompt;
    if (!promptEvent) return null;
    _deferredPrompt = null;
    notifyInstallState();
    try {
      promptEvent.prompt();
      const result = await promptEvent.userChoice;
      if (result.outcome === 'accepted') {
        setInstalled(true);
      }
      return result;
    } catch {
      return null;
    }
  }, []);

  const dismissUpdate = useCallback(() => {
    setUpdateAvailable(false);
    waitingSwRef.current = null;
  }, []);

  const applyUpdate = useCallback(() => {
    const sw = waitingSwRef.current;
    if (sw) {
      sw.postMessage({ type: 'SKIP_WAITING' });
      waitingSwRef.current = null;
    }
    window.location.reload();
  }, []);

  useEffect(() => {
    _installListeners.add(setInstallable);
    setInstallable(Boolean(_deferredPrompt));

    const handleAppInstalled = () => {
      setInstalled(true);
      setInstallable(false);
      _deferredPrompt = null;
    };

    const handleSWUpdated = (e) => {
      waitingSwRef.current = e.detail?.sw || null;
      setUpdateAvailable(true);
    };

    const handleSWRegistrationError = (err) => {
      setRegistrationError(err?.message || 'Service worker registration failed');
    };

    window.addEventListener('appinstalled', handleAppInstalled);
    window.addEventListener('sw-updated', handleSWUpdated);
    window.addEventListener('sw-registration-error', handleSWRegistrationError);

    return () => {
      _installListeners.delete(setInstallable);
      window.removeEventListener('appinstalled', handleAppInstalled);
      window.removeEventListener('sw-updated', handleSWUpdated);
      window.removeEventListener('sw-registration-error', handleSWRegistrationError);
    };
  }, []);

  return { installable, installed, updateAvailable, registrationError, promptInstall, dismissUpdate, applyUpdate };
}
