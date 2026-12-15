import React, { useState } from 'react';
import {
  Sparkles,
  CheckCircle2,
  FileCode2,
  Clock,
  Shield,
  Layers,
  HelpCircle,
  MessageSquare,
  XCircle,
  Check,
  Activity,
  Loader2,
} from 'lucide-react';
import type { StandardPlan, Task } from '../types';

interface PlanViewerProps {
  plan: StandardPlan | null | undefined;
  task: Task | undefined;
  isLoading: boolean;
  onGeneratePlan: () => void;
  onDecide: (decision: 'approve' | 'revise' | 'reject', selectedOption?: string, notes?: string) => void;
  isDecideLoading: boolean;
  isGenerateLoading: boolean;
}

export const PlanViewer: React.FC<PlanViewerProps> = ({
  plan,
  task,
  isLoading,
  onGeneratePlan,
  onDecide,
  isDecideLoading,
  isGenerateLoading,
}) => {
  const [selectedOptionId, setSelectedOptionId] = useState<string>('B');
  const [showRevisionModal, setShowRevisionModal] = useState(false);
  const [revisionNotes, setRevisionNotes] = useState('');

  if (!task) return null;

  if (isLoading || isGenerateLoading) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-8 text-center space-y-3 shadow-xs">
        <div className="w-12 h-12 rounded-xl bg-indigo-50 border border-indigo-200 text-indigo-600 flex items-center justify-center mx-auto animate-pulse">
          <Sparkles className="w-6 h-6 animate-spin" />
        </div>
        <h3 className="font-bold text-slate-900 text-sm">Menyusun Rencana Standar 3 Opsi...</h3>
        <p className="text-xs text-slate-500 max-w-md mx-auto">
          Tim virtual (PM, Lead Dev, QA) sedang menelusuri repositori dan merumuskan analisis dampak sebelum kode diubah.
        </p>
      </div>
    );
  }

  if (!plan) {
    if (task.status === 'proposed') {
      return (
        <div className="bg-amber-50/70 border border-amber-200 rounded-xl p-5 flex items-center gap-3 shadow-xs">
          <div className="w-10 h-10 rounded-xl bg-amber-100 border border-amber-200 text-amber-700 flex items-center justify-center shrink-0">
            <Clock className="w-5 h-5" />
          </div>
          <div className="space-y-0.5">
            <h3 className="font-bold text-amber-950 text-sm">Temuan AI Menunggu Persetujuan</h3>
            <p className="text-xs text-amber-800">
              Setujui temuan ini terlebih dahulu di panel <b>Gerbang Keputusan Human-in-the-Loop</b> di bawah sebelum membuat Rencana Standar 3 Opsi.
            </p>
          </div>
        </div>
      );
    }

    return (
      <div className="bg-white border border-slate-200 rounded-xl p-8 text-center space-y-4 shadow-xs">
        <div className="w-12 h-12 rounded-xl bg-slate-100 border border-slate-200 text-slate-500 flex items-center justify-center mx-auto">
          <Layers className="w-6 h-6" />
        </div>
        <div className="space-y-1">
          <h3 className="font-bold text-slate-900 text-sm">Belum Ada Rencana Terstruktur</h3>
          <p className="text-xs text-slate-500 max-w-md mx-auto">
            Sesuai aturan <i>"AI mengusulkan, manusia memutuskan"</i>, buat rencana komprehensif dengan 3 opsi solusi terlebih dahulu sebelum membuat patch kode.
          </p>
        </div>
        <button
          onClick={onGeneratePlan}
          className="inline-flex items-center gap-2 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-xs font-semibold shadow-xs transition-all cursor-pointer"
        >
          <Sparkles className="w-4 h-4" />
          <span>Formulasikan Rencana (3 Opsi)</span>
        </button>
      </div>
    );
  }

  const isApproved =
    task.status === 'approved' ||
    task.status === 'patch_ready' ||
    task.status === 'pr_created' ||
    task.status === 'merged_deploying' ||
    task.status === 'healed_verified' ||
    task.status === 'auto_rolled_back' ||
    Boolean(plan.selected_option);
  const isRejected = task.status === 'rejected';

  return (
    <div className="space-y-4">
      {/* Top Header Card: Summary & Scope */}
      <div className="bg-white border border-slate-200 rounded-xl p-5 shadow-xs space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-indigo-500" />
            <h3 className="font-mono text-xs font-bold text-slate-900 uppercase tracking-wider">
              Dokumen Rencana Standar (Standard Plan)
            </h3>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200 font-semibold">
              Rekomendasi Tim: {plan.recommendation}
            </span>
            {isApproved && (
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 font-bold">
                ✓ DISETUJUI (Opsi {plan.selected_option || selectedOptionId})
              </span>
            )}
            {isRejected && (
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-rose-50 text-rose-700 border border-rose-200 font-bold">
                ✕ DITOLAK
              </span>
            )}
          </div>
        </div>

        <div className="p-3 bg-slate-50 border border-slate-200/80 rounded-lg text-xs text-slate-700 leading-relaxed font-sans">
          <span className="font-bold text-slate-900 block mb-1">Ringkasan Masalah:</span>
          {plan.problem_summary}
        </div>

        {/* Knowns vs Unknowns */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
          <div className="p-3 bg-emerald-50/50 border border-emerald-100 rounded-lg space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-emerald-900">
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
              <span>Yang Dipastikan Diketahui AI:</span>
            </div>
            <ul className="text-[11px] text-emerald-800 space-y-1 pl-4 list-disc">
              {plan.knowns.map((k, idx) => (
                <li key={idx}>{k}</li>
              ))}
            </ul>
          </div>

          <div className="p-3 bg-amber-50/50 border border-amber-100 rounded-lg space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-amber-900">
              <HelpCircle className="w-3.5 h-3.5 text-amber-600" />
              <span>Perlu Konfirmasi Pemilik (Unknowns):</span>
            </div>
            <ul className="text-[11px] text-amber-800 space-y-1 pl-4 list-disc">
              {plan.unknowns.map((u, idx) => (
                <li key={idx}>{u}</li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      {/* Middle Section: 3 Comparative Options (A, B, C) */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <h4 className="text-xs font-bold font-mono text-slate-900 uppercase tracking-wider flex items-center gap-2">
            <Layers className="w-4 h-4 text-indigo-600" />
            <span>Pilihan Solusi (Pilih 1 Opsi):</span>
          </h4>
          <span className="text-[11px] text-slate-500 font-sans">Klik kartu opsi untuk memilih</span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          {plan.options.map((opt) => {
            const isSelected = selectedOptionId === opt.id;
            const isRecommended = plan.recommendation.includes(opt.id);

            return (
              <div
                key={opt.id}
                onClick={() => !isApproved && !isRejected && setSelectedOptionId(opt.id)}
                className={`relative rounded-xl border p-4 transition-all cursor-pointer flex flex-col justify-between ${
                  isSelected
                    ? 'bg-indigo-50/30 border-indigo-500 shadow-sm ring-2 ring-indigo-500/20'
                    : 'bg-white border-slate-200 hover:border-slate-300'
                } ${isApproved || isRejected ? 'cursor-default' : ''}`}
              >
                {/* Header */}
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <span
                        className={`w-6 h-6 rounded-full flex items-center justify-center font-bold text-xs ${
                          isSelected ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-700'
                        }`}
                      >
                        {opt.id}
                      </span>
                      <span className="font-bold text-xs text-slate-900">{opt.title}</span>
                    </div>
                    {isRecommended && (
                      <span className="text-[10px] bg-amber-100 text-amber-800 font-semibold px-2 py-0.5 rounded-full border border-amber-200 flex items-center gap-1">
                        <Sparkles className="w-3 h-3" /> Rekomendasi
                      </span>
                    )}
                  </div>

                  {/* Steps */}
                  <div className="space-y-1 pt-1">
                    <span className="text-[10px] font-mono font-bold text-slate-500 uppercase">Langkah Solusi:</span>
                    <ul className="text-xs text-slate-700 space-y-1 pl-4 list-disc">
                      {opt.steps.map((st, i) => (
                        <li key={i}>{st}</li>
                      ))}
                    </ul>
                  </div>

                  {/* Affected Files */}
                  {opt.affected_files && opt.affected_files.length > 0 && (
                    <div className="space-y-1 pt-1">
                      <span className="text-[10px] font-mono font-bold text-slate-500 uppercase">Berkas Terdampak:</span>
                      <div className="flex flex-wrap gap-1">
                        {opt.affected_files.map((f, i) => (
                          <span
                            key={i}
                            className="text-[10px] font-mono bg-slate-100 text-slate-800 px-1.5 py-0.5 rounded border border-slate-200 flex items-center gap-1 truncate max-w-[200px]"
                          >
                            <FileCode2 className="w-3 h-3 text-slate-500" />
                            {f}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {/* Footer of option card */}
                <div className="pt-3 mt-3 border-t border-slate-100 space-y-1.5 text-[11px]">
                  <div className="flex items-center justify-between text-slate-600">
                    <span className="flex items-center gap-1 font-mono">
                      <Clock className="w-3 h-3 text-slate-400" /> Usaha:
                    </span>
                    <span className="font-semibold text-slate-800">{opt.estimated_effort}</span>
                  </div>
                  <div className="text-slate-600">
                    <span className="font-mono text-slate-500">Risiko: </span>
                    <span className="text-amber-700">{opt.risks}</span>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Impact Assessment Table */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-2.5">
        <h4 className="text-xs font-bold font-mono text-slate-900 uppercase tracking-wider flex items-center gap-2">
          <Activity className="w-4 h-4 text-emerald-600" />
          <span>Matriks Analisis Dampak (Impact Assessment):</span>
        </h4>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs">
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1">
            <span className="text-[10px] font-mono font-bold text-slate-500 uppercase block">Fungsionalitas:</span>
            <span className="text-slate-800 font-medium">{plan.impact.functionality}</span>
          </div>
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1">
            <span className="text-[10px] font-mono font-bold text-slate-500 uppercase block">Integritas Data:</span>
            <span className="text-slate-800 font-medium">{plan.impact.data_integrity}</span>
          </div>
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1">
            <span className="text-[10px] font-mono font-bold text-slate-500 uppercase block">Performa & Resource:</span>
            <span className="text-slate-800 font-medium">{plan.impact.performance}</span>
          </div>
          <div className="p-3 bg-slate-50 border border-slate-200 rounded-lg space-y-1">
            <span className="text-[10px] font-mono font-bold text-slate-500 uppercase block">Keamanan & Privasi:</span>
            <span className="text-slate-800 font-medium">{plan.impact.security}</span>
          </div>
        </div>
      </div>

      {/* Test Suggestions from QA & Questions for Owner */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-2">
          <span className="text-xs font-bold font-mono text-slate-900 uppercase tracking-wider flex items-center gap-1.5">
            <Shield className="w-4 h-4 text-indigo-600" />
            <span>Saran Pengujian (Dari QA):</span>
          </span>
          <ul className="text-xs text-slate-700 space-y-1 pl-4 list-disc">
            {plan.test_suggestions.map((ts, idx) => (
              <li key={idx}>{ts}</li>
            ))}
          </ul>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-2">
          <span className="text-xs font-bold font-mono text-slate-900 uppercase tracking-wider flex items-center gap-1.5">
            <HelpCircle className="w-4 h-4 text-amber-600" />
            <span>Pertanyaan Penegasan Pemilik:</span>
          </span>
          <ul className="text-xs text-slate-700 space-y-1 pl-4 list-disc">
            {plan.questions_for_owner.map((q, idx) => (
              <li key={idx}>{q}</li>
            ))}
          </ul>
        </div>
      </div>

      {/* Decision Gate Actions Bar */}
      {!isApproved && !isRejected && (
        <div className="bg-slate-900 text-white rounded-xl p-4 shadow-md flex items-center justify-between flex-wrap gap-3">
          <div>
            <div className="text-xs font-bold text-slate-200 flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-amber-400 animate-pulse" />
              <span>Gerbang Keputusan Pemilik (AI Mengusulkan, Manusia Memutuskan)</span>
            </div>
            <div className="text-[11px] text-slate-400">
              Opsi terpilih saat ini: <span className="font-bold text-white">Opsi {selectedOptionId}</span>
            </div>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              onClick={() => onDecide('approve', selectedOptionId)}
              disabled={isDecideLoading}
              className="inline-flex items-center gap-1.5 bg-emerald-600 hover:bg-emerald-500 text-white px-3.5 py-2 rounded-lg text-xs font-bold shadow-xs transition-all cursor-pointer disabled:opacity-50"
            >
              {isDecideLoading ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Check className="w-3.5 h-3.5" />
              )}
              <span>
                {isDecideLoading
                  ? `Menyusun Patch Opsi ${selectedOptionId}...`
                  : `Setujui & Sintesis Patch (Opsi ${selectedOptionId})`}
              </span>
            </button>

            <button
              onClick={() => setShowRevisionModal(true)}
              disabled={isDecideLoading}
              className="inline-flex items-center gap-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 px-3.5 py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer disabled:opacity-50"
            >
              <MessageSquare className="w-3.5 h-3.5" />
              <span>Minta Revisi...</span>
            </button>

            <button
              onClick={() => onDecide('reject')}
              disabled={isDecideLoading}
              className="inline-flex items-center gap-1.5 bg-rose-950/60 hover:bg-rose-900 text-rose-300 border border-rose-800/80 px-3 py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer disabled:opacity-50"
            >
              <XCircle className="w-3.5 h-3.5" />
              <span>Tolak</span>
            </button>
          </div>
          {isDecideLoading && (
            <div className="mt-2 px-3 py-2 rounded-lg bg-emerald-950/60 border border-emerald-700/60 flex items-center gap-2 text-xs font-mono text-emerald-200">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-emerald-400 shrink-0" />
              <span>
                Sedang memproses persetujuan Opsi {selectedOptionId} &amp; menyusun patch kode...
              </span>
            </div>
          )}
        </div>
      )}

      {/* Revision Modal Dialog */}
      {showRevisionModal && (
        <div className="fixed inset-0 bg-slate-900/60 backdrop-blur-xs flex items-center justify-center p-4 z-50">
          <div className="bg-white rounded-xl border border-slate-200 shadow-xl max-w-md w-full p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="font-bold text-slate-900 text-sm">Umpan Balik / Permintaan Revisi</h3>
              <button
                onClick={() => setShowRevisionModal(false)}
                className="text-slate-400 hover:text-slate-600"
              >
                ✕
              </button>
            </div>
            <p className="text-xs text-slate-600">
              Tuliskan instruksi atau preferensi khusus yang Anda inginkan agar tim virtual merumuskan ulang rencana.
            </p>
            <textarea
              value={revisionNotes}
              onChange={(e) => setRevisionNotes(e.target.value)}
              placeholder="Contoh: Saya lebih menyukai Opsi A tetapi tolong sertakan pengecekan fallback avatar default..."
              rows={4}
              className="w-full text-xs p-3 rounded-lg border border-slate-200 focus:outline-indigo-500 font-sans"
            />
            <div className="flex justify-end gap-2">
              <button
                onClick={() => setShowRevisionModal(false)}
                className="px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 hover:bg-slate-100"
              >
                Batal
              </button>
              <button
                onClick={() => {
                  onDecide('revise', undefined, revisionNotes);
                  setShowRevisionModal(false);
                  setRevisionNotes('');
                }}
                className="px-3.5 py-1.5 rounded-lg text-xs font-bold text-white bg-indigo-600 hover:bg-indigo-700"
              >
                Kirim Revisi
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
