import React, { useState, useEffect } from 'react';
import {
  Sparkles,
  Sun,
  Copy,
  Check,
  X,
  RotateCw,
} from 'lucide-react';
import type { MorningDigest } from '../types';
import { api } from '../api/client';
import { useLanguage } from '../context/LanguageContext';

interface MorningDigestModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const MorningDigestModal: React.FC<MorningDigestModalProps> = ({
  isOpen,
  onClose,
}) => {
  const { t, language } = useLanguage();
  const [digest, setDigest] = useState<MorningDigest | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    const fetchDigest = async () => {
      setIsLoading(true);
      try {
        const data = await api.getMorningDigest(language);
        if (active) setDigest(data);
      } catch {
        if (active) setDigest(null);
      } finally {
        if (active) setIsLoading(false);
      }
    };
    void fetchDigest();
    return () => {
      active = false;
    };
  }, [isOpen, language]);

  const handleCopy = () => {
    if (digest?.formatted_markdown) {
      navigator.clipboard.writeText(digest.formatted_markdown);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4 z-50"
      onClick={onClose}
    >
      <div
        className="bg-white rounded-2xl border border-slate-200 shadow-2xl max-w-xl w-full overflow-hidden flex flex-col max-h-[90vh]"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="bg-gradient-to-r from-amber-500 via-orange-500 to-indigo-600 p-5 text-white flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-white/20 backdrop-blur-md flex items-center justify-center text-white">
              <Sun className="w-6 h-6 text-amber-200" />
            </div>
            <div>
              <h2 className="font-bold text-sm text-white">{t.morningDigest.title}</h2>
              <p className="text-[11px] text-amber-100 font-mono">
                {digest?.date || t.morningDigest.defaultSubtitle}
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="w-8 h-8 rounded-lg bg-black/10 hover:bg-black/20 flex items-center justify-center text-white transition-all cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto space-y-4 flex-1">
          {isLoading ? (
            <div className="py-12 text-center space-y-3">
              <RotateCw className="w-8 h-8 animate-spin text-amber-500 mx-auto" />
              <p className="text-xs text-slate-500">{t.morningDigest.loading}</p>
            </div>
          ) : digest ? (
            <>
              {/* Aggregated Metrics Cards */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                <div className="p-3 bg-slate-50 rounded-xl border border-slate-200 text-center">
                  <span className="text-[10px] font-mono text-slate-500 uppercase block">{t.morningDigest.activeTasks}</span>
                  <span className="font-bold text-base text-slate-900">
                    {digest.metrics.total_active_tasks}
                  </span>
                </div>
                <div className="p-3 bg-amber-50 rounded-xl border border-amber-200 text-center">
                  <span className="text-[10px] font-mono text-amber-700 uppercase block">{t.morningDigest.needsApproval}</span>
                  <span className="font-bold text-base text-amber-800">
                    {digest.metrics.tasks_waiting_decision}
                  </span>
                </div>
                <div className="p-3 bg-indigo-50 rounded-xl border border-indigo-200 text-center">
                  <span className="text-[10px] font-mono text-indigo-700 uppercase block">{t.morningDigest.new24h}</span>
                  <span className="font-bold text-base text-indigo-800">
                    {digest.metrics.new_issues_24h}
                  </span>
                </div>
                <div className="p-3 bg-emerald-50 rounded-xl border border-emerald-200 text-center">
                  <span className="text-[10px] font-mono text-emerald-700 uppercase block">{t.morningDigest.stalePrs}</span>
                  <span className="font-bold text-base text-emerald-800">
                    {digest.metrics.stale_prs_count}
                  </span>
                </div>
              </div>

              {/* Narrative Summary */}
              <div className="p-4 bg-amber-50/40 border border-amber-100 rounded-xl space-y-1.5">
                <span className="text-[10px] font-mono font-bold text-amber-800 uppercase flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-amber-600" />
                  <span>{t.morningDigest.narrativeTitle}</span>
                </span>
                <p className="text-xs text-slate-700 leading-relaxed font-sans">
                  {digest.narrative_summary}
                </p>
              </div>

              {/* Top Focus Action */}
              <div className="p-4 bg-indigo-50 border border-indigo-200 rounded-xl space-y-1">
                <span className="text-[10px] font-mono font-bold text-indigo-800 uppercase block">
                  {t.morningDigest.topActionTitle}
                </span>
                <p className="text-xs font-semibold text-indigo-950">
                  {digest.top_action_today}
                </p>
              </div>

              {/* Formatted Markdown Preview */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px] text-slate-500 font-mono">
                  <span>{t.morningDigest.markdownLabel}</span>
                  <button
                    onClick={handleCopy}
                    className="flex items-center gap-1 text-indigo-600 hover:text-indigo-800 font-semibold cursor-pointer"
                  >
                    {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                    <span>{copied ? t.morningDigest.copied : t.morningDigest.copyBtn}</span>
                  </button>
                </div>
                <pre className="text-[11px] font-mono p-3 bg-slate-900 text-slate-100 rounded-xl overflow-x-auto whitespace-pre-wrap leading-relaxed max-h-44">
                  {digest.formatted_markdown}
                </pre>
              </div>
            </>
          ) : (
            <div className="py-8 text-center text-slate-500 text-xs">
              {t.morningDigest.loadError}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="p-4 bg-slate-50 border-t border-slate-200 flex justify-between items-center">
          <span className="text-[10px] font-mono text-slate-400">
            {t.morningDigest.footerNote}
          </span>
          <button
            onClick={onClose}
            className="px-4 py-2 bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold rounded-lg cursor-pointer"
          >
            {t.morningDigest.closeBtn}
          </button>
        </div>
      </div>
    </div>
  );
};
