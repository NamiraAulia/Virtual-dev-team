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
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 backdrop-blur-xs p-4"
      onClick={onClose}
    >
      <div
        className="bg-white border border-slate-200 rounded-2xl max-w-lg w-full p-6 shadow-2xl space-y-5"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between pb-3 border-b border-slate-100">
          <div className="flex items-center gap-2">
            <span className="p-2 bg-rose-100 text-rose-700 rounded-xl">
              <Zap className="w-5 h-5" />
            </span>
            <div>
              <h3 className="text-sm font-bold text-slate-900">{t.sentryModal.title}</h3>
              <p className="text-[11px] font-mono text-slate-500">{t.sentryModal.subtitle}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="text-slate-400 hover:text-slate-600 p-1.5 rounded-lg hover:bg-slate-100 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Webhook URL Field */}
        <div className="space-y-1.5">
          <label className="text-xs font-mono font-bold text-slate-700 block">
            {t.sentryModal.endpointLabel}
          </label>
          <div className="flex items-center gap-2">
            <input
              type="text"
              readOnly
              value={webhookUrl}
              className="flex-1 bg-slate-50 border border-slate-200 rounded-xl px-3 py-2 text-xs font-mono text-slate-800 select-all"
            />
            <button
              onClick={handleCopy}
              className="flex items-center gap-1 bg-indigo-50 hover:bg-indigo-100 text-indigo-700 px-3 py-2 rounded-xl text-xs font-bold font-mono transition-colors border border-indigo-200 cursor-pointer"
            >
              {copied ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copied ? t.sentryModal.copied : t.sentryModal.copy}</span>
            </button>
          </div>
        </div>

        {/* Step-by-step Guide */}
        <div className="p-3 bg-slate-50 border border-slate-200 rounded-xl space-y-2 text-xs font-mono text-slate-700">
          <div className="font-bold text-slate-900 flex items-center gap-1.5">
            <span>{t.sentryModal.guideTitle}</span>
          </div>
          <ol className="list-decimal list-inside space-y-1 text-[11px] text-slate-600">
            <li>{t.sentryModal.step1}</li>
            <li>{t.sentryModal.step2}</li>
            <li>{t.sentryModal.step3}</li>
            <li>{t.sentryModal.step4}</li>
          </ol>
        </div>

        {/* Test Alert Simulator Button */}
        <div className="pt-2 border-t border-slate-100 flex flex-col gap-2">
          <button
            onClick={handleSimulateAlert}
            disabled={isSimulating}
            className="w-full flex items-center justify-center gap-2 bg-rose-600 hover:bg-rose-700 active:bg-rose-800 text-white font-mono font-bold text-xs py-2.5 rounded-xl transition-all shadow-xs disabled:opacity-50 cursor-pointer"
          >
            <Terminal className="w-4 h-4" />
            <span>{isSimulating ? t.sentryModal.simulatingBtn : t.sentryModal.simulateBtn}</span>
          </button>

          {simulationResult && (
            <div className="p-2.5 bg-slate-900 text-slate-200 rounded-xl font-mono text-[11px] text-center border border-slate-800">
              {simulationResult}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
