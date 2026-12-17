import { useState } from 'react';
import {
  Users,
  Send,
  Sparkles,
  Bot,
  Shield,
  Code,
  Briefcase,
  RotateCw,
  AlertCircle,
} from 'lucide-react';
import type { Task, MeetingSummary } from '../types';
import { api } from '../api/client';
import { useLanguage } from '../context/LanguageContext';

interface TeamDiscussionProps {
  task: Task | undefined;
  onRefreshTask?: () => void;
}

interface ChatMessage {
  sender: 'owner' | 'pm' | 'developer' | 'qa';
  senderName: string;
  text: string;
  timestamp: string;
}

const ROLE_SKILLS_MAP: Record<'pm' | 'developer' | 'qa', string[]> = {
  pm: ['Product Discovery', 'RICE Trade-offs', 'UX & Scope', 'Consensus'],
  developer: ['Codebase Mapping', 'Modular Design', 'Blast-Radius', 'Security Impl'],
  qa: ['Edge-Case Matrix', 'Regression Risk', 'Security Audit', 'Test Strategy'],
};

export const TeamDiscussion: React.FC<TeamDiscussionProps> = ({ task }) => {
  const { language, t } = useLanguage();
  const [activeRole, setActiveRole] = useState<'pm' | 'developer' | 'qa'>('pm');
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [inputMessage, setInputMessage] = useState('');
  const [meetingTopic, setMeetingTopic] = useState('');
  const [isSending, setIsSending] = useState(false);
  const [meetingSummary, setMeetingSummary] = useState<MeetingSummary | null>(null);
  const [meetingError, setMeetingError] = useState<string | null>(null);
  const [isMeetingRunning, setIsMeetingRunning] = useState(false);
  const [prevTaskId, setPrevTaskId] = useState(task?.id);

  // Reset conversation & meeting state when switching to a different task
  if (prevTaskId !== task?.id) {
    setPrevTaskId(task?.id);
    setMessages([]);
    setMeetingSummary(null);
    setMeetingTopic('');
    setMeetingError(null);
    setInputMessage('');
  }

  if (!task) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-slate-500 text-xs">
        {t.teamDiscussion.emptyState}
      </div>
    );
  }

  const getRoleDisplayName = (role: 'pm' | 'developer' | 'qa') =>
    role === 'pm'
      ? t.teamDiscussion.rolePm
      : role === 'developer'
      ? t.teamDiscussion.roleDev
      : t.teamDiscussion.roleQa;

  const handleSendMessage = async (e?: React.FormEvent) => {
    if (e) e.preventDefault();
    if (!inputMessage.trim() || isSending) return;

    const userText = inputMessage.trim();
    setInputMessage('');
    const now = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

    setMessages((prev) => [
      ...prev,
      {
        sender: 'owner',
        senderName: t.teamDiscussion.ownerSender,
        text: userText,
        timestamp: now,
      },
    ]);

    const historyPayload = messages.slice(-8).map((m) => ({
      sender: m.senderName,
      text: m.text,
    }));

    setIsSending(true);
    try {
      const resp = await api.chatWithRole(task.id, activeRole, userText, language, historyPayload);
      const roleName = getRoleDisplayName(activeRole);

      setMessages((prev) => [
        ...prev,
        {
          sender: activeRole,
          senderName: roleName,
          text: resp.message,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          sender: activeRole,
          senderName: t.teamDiscussion.systemSender,
          text: t.teamDiscussion.chatError,
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ]);
    } finally {
      setIsSending(false);
    }
  };

  const handleRunMeeting = async () => {
    setIsMeetingRunning(true);
    setMeetingError(null);
    try {
      const summary = await api.conductMeeting(task.id, language, meetingTopic);
      setMeetingSummary(summary);
    } catch {
      setMeetingError(t.teamDiscussion.meetingError);
    } finally {
      setIsMeetingRunning(false);
    }
  };

  const handleFollowUpFromMeeting = (role: 'pm' | 'developer' | 'qa') => {
    if (!meetingSummary) return;
    setActiveRole(role);
    setInputMessage(t.teamDiscussion.followUpPrefix.replace('{topic}', meetingSummary.topic));
  };

  return (
    <div className="space-y-4">
      {/* Top Banner: Multi-Role Team & 3-Round Brainstorm */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-xs space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-indigo-50 border border-indigo-200 flex items-center justify-center text-indigo-600">
              <Users className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-bold text-xs text-slate-900">{t.teamDiscussion.headerTitle}</h3>
              <p className="text-[11px] text-slate-500">
                {t.teamDiscussion.headerSubtitle}
              </p>
            </div>
          </div>

          <button
            onClick={handleRunMeeting}
            disabled={isMeetingRunning}
            className="inline-flex items-center gap-1.5 bg-gradient-to-r from-indigo-600 to-violet-600 hover:from-indigo-700 hover:to-violet-700 text-white px-3.5 py-2 rounded-lg text-xs font-bold shadow-xs transition-all cursor-pointer disabled:opacity-50"
          >
            {isMeetingRunning ? (
              <>
                <RotateCw className="w-3.5 h-3.5 animate-spin" />
                <span>{t.teamDiscussion.meetingRunning}</span>
              </>
            ) : (
              <>
                <Sparkles className="w-3.5 h-3.5" />
                <span>{t.teamDiscussion.startMeetingBtn}</span>
              </>
            )}
          </button>
        </div>

        <input
          type="text"
          value={meetingTopic}
          onChange={(e) => setMeetingTopic(e.target.value)}
          placeholder={t.teamDiscussion.topicPlaceholder}
          className="w-full text-xs px-3 py-2 rounded-lg border border-slate-200 bg-slate-50 focus:bg-white focus:outline-indigo-500 font-sans"
        />

        {meetingError && (
          <div className="p-2.5 bg-rose-50 border border-rose-200 rounded-lg flex items-center gap-2 text-rose-800 text-xs">
            <AlertCircle className="w-4 h-4 text-rose-600 shrink-0" />
            <span>{meetingError}</span>
          </div>
        )}
      </div>

      {/* Meeting Summary Card if meeting has run */}
      {meetingSummary && (
        <div className="bg-indigo-900 text-white rounded-xl p-5 shadow-md space-y-3.5 border border-indigo-800">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <span className="text-xs font-mono font-bold tracking-wider uppercase text-indigo-200 flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-amber-300" />
              <span>{t.teamDiscussion.summaryTitle}</span>
            </span>
            <span className="text-[10px] text-indigo-300 font-mono">
              {t.teamDiscussion.topicLabel} {meetingSummary.topic}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            {meetingSummary.turns.map((turn, i) => (
              <div key={i} className="p-3 bg-indigo-950/60 rounded-lg border border-indigo-800/80 space-y-1.5">
                <span className="text-[10px] font-mono font-bold text-amber-300 block uppercase">
                  {t.teamDiscussion.roundPrefix} {turn.round_number}: {turn.speaker_name}
                </span>
                <p className="text-[11px] text-indigo-100 leading-relaxed font-sans">{turn.statement}</p>
              </div>
            ))}
          </div>

          <div className="p-3 bg-indigo-950/90 rounded-lg border border-indigo-700/80 text-xs space-y-2">
            <span className="font-bold text-amber-300 block">{t.teamDiscussion.consensusLabel}</span>
            <p className="text-indigo-100 leading-relaxed font-sans">{meetingSummary.consensus_summary}</p>
            <div className="pt-1 flex items-center gap-2 flex-wrap">
              <span className="text-[10px] text-indigo-300 font-mono">{t.teamDiscussion.followUpLabel}</span>
              <button
                onClick={() => handleFollowUpFromMeeting('pm')}
                className="px-2 py-1 rounded bg-indigo-800 hover:bg-indigo-700 text-[10px] font-semibold text-white cursor-pointer"
              >
                {t.teamDiscussion.followUpPm}
              </button>
              <button
                onClick={() => handleFollowUpFromMeeting('developer')}
                className="px-2 py-1 rounded bg-indigo-800 hover:bg-indigo-700 text-[10px] font-semibold text-white cursor-pointer"
              >
                {t.teamDiscussion.followUpDev}
              </button>
              <button
                onClick={() => handleFollowUpFromMeeting('qa')}
                className="px-2 py-1 rounded bg-indigo-800 hover:bg-indigo-700 text-[10px] font-semibold text-white cursor-pointer"
              >
                {t.teamDiscussion.followUpQa}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Role Tabs for Chat */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-xs overflow-hidden flex flex-col h-[480px]">
        {/* Role Selector Header */}
        <div className="bg-slate-50 border-b border-slate-200 p-2.5 flex items-center justify-between">
          <div className="flex items-center gap-1.5 flex-wrap">
            <button
              onClick={() => setActiveRole('pm')}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                activeRole === 'pm'
                  ? 'bg-white text-indigo-700 shadow-xs border border-slate-200'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Briefcase className="w-3.5 h-3.5 text-indigo-600" />
              <span>{t.teamDiscussion.rolePmShort}</span>
            </button>

            <button
              onClick={() => setActiveRole('developer')}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                activeRole === 'developer'
                  ? 'bg-white text-indigo-700 shadow-xs border border-slate-200'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Code className="w-3.5 h-3.5 text-indigo-600" />
              <span>{t.teamDiscussion.roleDev}</span>
            </button>

            <button
              onClick={() => setActiveRole('qa')}
              className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                activeRole === 'qa'
                  ? 'bg-white text-indigo-700 shadow-xs border border-slate-200'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Shield className="w-3.5 h-3.5 text-indigo-600" />
              <span>{t.teamDiscussion.roleQa}</span>
            </button>
          </div>

          <span className="text-[11px] text-slate-400 font-mono hidden sm:inline">
            {t.teamDiscussion.personaLabel} {activeRole.toUpperCase()}
          </span>
        </div>

        {/* Active Role Skills Bar */}
        <div className="px-3 py-1.5 bg-indigo-50/60 border-b border-slate-200 flex items-center gap-1.5 flex-wrap">
          <span className="text-[10px] font-mono font-bold text-indigo-700 uppercase">{t.teamDiscussion.skillsLabel}</span>
          {ROLE_SKILLS_MAP[activeRole].map((skill) => (
            <span
              key={skill}
              className="px-2 py-0.5 rounded-full bg-white border border-indigo-200 text-[10px] font-medium text-indigo-800"
            >
              {skill}
            </span>
          ))}
        </div>

        {/* Chat History Box */}
        <div className="flex-1 p-4 overflow-y-auto space-y-3 bg-slate-50/50">
          {messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center text-slate-400 text-xs space-y-1">
              <Bot className="w-8 h-8 text-slate-300 mb-1" />
              <p className="font-semibold text-slate-600">
                {t.teamDiscussion.emptyChatTitle.replace('{role}', getRoleDisplayName(activeRole))}
              </p>
              <p className="text-[11px] max-w-sm">
                {t.teamDiscussion.emptyChatHint}
              </p>
            </div>
          ) : (
            messages.map((m, idx) => {
              const isMe = m.sender === 'owner';
              return (
                <div key={idx} className={`flex flex-col ${isMe ? 'items-end' : 'items-start'}`}>
                  <span className="text-[10px] text-slate-400 font-mono mb-0.5 px-1">
                    {m.senderName} • {m.timestamp}
                  </span>
                  <div
                    className={`max-w-[80%] rounded-xl px-3.5 py-2.5 text-xs leading-relaxed ${
                      isMe
                        ? 'bg-indigo-600 text-white rounded-tr-none'
                        : 'bg-white border border-slate-200 text-slate-800 rounded-tl-none shadow-xs'
                    }`}
                  >
                    {m.text}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Input Message Form */}
        <form onSubmit={handleSendMessage} className="p-3 bg-white border-t border-slate-200 flex gap-2">
          <input
            type="text"
            value={inputMessage}
            onChange={(e) => setInputMessage(e.target.value)}
            placeholder={t.teamDiscussion.inputPlaceholder.replace('{role}', getRoleDisplayName(activeRole))}
            disabled={isSending}
            className="flex-1 text-xs p-2.5 rounded-lg border border-slate-200 focus:outline-indigo-500 font-sans"
          />
          <button
            type="submit"
            disabled={!inputMessage.trim() || isSending}
            className="inline-flex items-center gap-1.5 bg-indigo-600 hover:bg-indigo-700 text-white px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer disabled:opacity-40"
          >
            {isSending ? <RotateCw className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
            <span>{t.teamDiscussion.sendBtn}</span>
          </button>
        </form>
      </div>
    </div>
  );
};
