import React, { useState, useEffect } from 'react';
import { Zap, Copy, Check, Terminal, X } from 'lucide-react';
import axios from 'axios';
import { API_BASE_URL, apiClient } from '../api/client';
import { useLanguage } from '../context/LanguageContext';

interface SentryModalProps {
  isOpen: boolean;
  onClose: () => void;
  onTestTriggered?: () => void;
  defaultRepo?: string;
}

export const SentryModal: React.FC<SentryModalProps> = ({
  isOpen,
  onClose,
  onTestTriggered,
  defaultRepo = 'NamiraAulia/gopos-app',
}) => {
  const { t } = useLanguage();
  const [copied, setCopied] = useState(false);
  const [isSimulating, setIsSimulating] = useState(false);
  const [simulationResult, setSimulationResult] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const webhookUrl = `${API_BASE_URL}/webhooks/sentry`;

  const handleCopy = () => {
    navigator.clipboard.writeText(webhookUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleSimulateAlert = async () => {
    setIsSimulating(true);
    setSimulationResult(null);

    const testPayload = {
      event: {
        title: "TypeError: Cannot read properties of undefined (reading 'avatar')",
        culprit: "src/components/UserProfileCard.tsx:42",
        location: "src/components/UserProfileCard.tsx:42",
      },
      project_slug: defaultRepo,
    };

    try {
      const res = await apiClient.post('/webhooks/sentry', testPayload);
      const data = res.data;
      setSimulationResult(
        t.sentryModal.simulateSuccess.replace('{taskId}', data.task_id || 'OK')
      );
      if (onTestTriggered) onTestTriggered();
    } catch (err: unknown) {
      if (axios.isAxiosError(err) && err.response) {
        setSimulationResult(
          t.sentryModal.simulateFailed.replace(
            '{detail}',
            err.response.data?.detail || err.message
          )
        );
      } else {
        setSimulationResult(
          t.sentryModal.simulateOffline.replace('{url}', webhookUrl)
        );
      }
    } finally {
      setIsSimulating(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-light-scrim/50 p-4"
      onClick={onClose}
    >
      <div
        className="bg-light-surface-container-lowest border border-light-outline-variant rounded-2xl max-w-lg w-full p-6 shadow-2xl space-y-5"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between pb-3 border-b border-light-outline-variant/40">
          <div className="flex items-center gap-2">
            <span className="p-2 bg-light-error-container text-light-error rounded-xl">
              <Zap className="w-5 h-5" />
            </span>
            <div>
              <h3 className="text-sm font-bold text-light-on-surface">{t.sentryModal.title}</h3>
              <p className="text-[11px] font-code text-light-on-surface-variant">{t.sentryModal.subtitle}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-light-on-surface-variant hover:text-light-on-surface-variant p-1.5 rounded-lg hover:bg-light-surface-container cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Webhook URL Field */}
        <div className="space-y-1.5">
          <label className="text-xs font-code font-bold text-light-on-surface block">
            {t.sentryModal.endpointLabel}
          </label>
          <div className="flex items-center gap-2">
            <input
              type="text"
              readOnly
              value={webhookUrl}
              className="flex-1 bg-light-surface-container-low border border-light-outline-variant rounded-xl px-3 py-2 text-xs font-code text-light-on-surface select-all"
            />
            <button
              onClick={handleCopy}
              className="flex items-center gap-1 bg-light-secondary-container hover:bg-light-secondary-container text-light-primary px-3 py-2 rounded-xl text-xs font-bold font-code transition-colors border border-light-outline-variant cursor-pointer"
            >
              {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copied ? t.sentryModal.copied : t.sentryModal.copy}</span>
            </button>
          </div>
        </div>

        {/* Step-by-step Guide */}
        <div className="p-3 bg-light-surface-container-low border border-light-outline-variant rounded-xl space-y-2 text-xs font-code text-light-on-surface">
          <div className="font-bold text-light-on-surface flex items-center gap-1.5">
            <span>{t.sentryModal.guideTitle}</span>
          </div>
          <ol className="list-decimal list-inside space-y-1 text-[11px] text-light-on-surface-variant">
            <li>{t.sentryModal.step1}</li>
            <li>{t.sentryModal.step2}</li>
            <li>{t.sentryModal.step3}</li>
            <li>{t.sentryModal.step4}</li>
          </ol>
        </div>

        {/* Test Alert Simulator Button */}
        <div className="pt-2 border-t border-light-outline-variant/40 flex flex-col gap-2">
          <button
            onClick={handleSimulateAlert}
            disabled={isSimulating}
            className="w-full flex items-center justify-center gap-2 bg-light-error hover:bg-light-on-error-container active:bg-rose-800 text-white font-code font-bold text-xs py-2.5 rounded-xl transition-all pixel-shadow disabled:opacity-50 cursor-pointer"
          >
            <Terminal className="w-4 h-4" />
            <span>{isSimulating ? t.sentryModal.simulatingBtn : t.sentryModal.simulateBtn}</span>
          </button>

          {simulationResult && (
            <div className="p-2.5 bg-light-inverse-surface text-slate-200 rounded-xl font-code text-[11px] text-center border border-slate-800">
              {simulationResult}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
