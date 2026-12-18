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
      <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow p-8 text-center text-light-on-surface-variant text-xs font-code">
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
      <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow p-4 space-y-3">
        <div className="flex items-center justify-between flex-wrap gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 bg-light-secondary-container border border-light-outline-variant flex items-center justify-center text-light-primary">
              <Users className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-headline text-xs text-light-on-surface">{t.teamDiscussion.headerTitle}</h3>
              <p className="font-body text-[11px] text-light-on-surface-variant">
                {t.teamDiscussion.headerSubtitle}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRunMeeting}
            disabled={isMeetingRunning}
            className="inline-flex items-center gap-1.5 bg-light-primary hover:bg-light-primary-container text-light-on-primary border border-light-outline-variant pixel-shadow px-3.5 py-2 font-label text-[11px] transition-colors cursor-pointer disabled:opacity-50"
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
          className="w-full text-xs px-3 py-2 border border-light-outline-variant bg-light-surface-container-low focus:bg-light-surface-container-lowest focus:outline-none focus:border-light-primary font-body text-light-on-surface"
        />

        {meetingError && (
          <div className="p-2.5 bg-light-error-container border border-light-error flex items-center gap-2 text-light-on-error-container text-xs">
            <AlertCircle className="w-4 h-4 text-light-error shrink-0" />
            <span>{meetingError}</span>
          </div>
        )}
      </div>

      {/* Meeting Summary Card if meeting has run */}
      {meetingSummary && (
        <div className="bg-light-inverse-surface text-light-inverse-on-surface border-2 border-light-outline-variant pixel-shadow-lg p-5 space-y-3.5">
          <div className="flex items-center justify-between flex-wrap gap-2">
            <span className="font-label text-xs uppercase text-warning-container flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-warning-container" />
              <span>{t.teamDiscussion.summaryTitle}</span>
            </span>
            <span className="text-[10px] text-light-surface-container-high font-code">
              {t.teamDiscussion.topicLabel} {meetingSummary.topic}
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            {meetingSummary.turns.map((turn, i) => (
              <div key={i} className="p-3 bg-light-on-surface/40 border border-light-outline space-y-1.5">
                <span className="text-[10px] font-label text-warning-container block uppercase">
                  {t.teamDiscussion.roundPrefix} {turn.round_number}: {turn.speaker_name}
                </span>
                <p className="text-[11px] text-light-surface leading-relaxed font-body">{turn.statement}</p>
              </div>
            ))}
          </div>

          <div className="p-3 bg-light-primary-container border border-light-outline text-xs space-y-2">
            <span className="font-label text-[11px] text-warning-container block">{t.teamDiscussion.consensusLabel}</span>
            <p className="text-light-on-primary-container leading-relaxed font-body">{meetingSummary.consensus_summary}</p>
            <div className="pt-1 flex items-center gap-2 flex-wrap">
              <span className="text-[10px] text-light-inverse-primary font-code">{t.teamDiscussion.followUpLabel}</span>
              <button
                type="button"
                onClick={() => handleFollowUpFromMeeting('pm')}
                className="px-2 py-1 bg-light-primary hover:bg-light-primary-container border border-light-inverse-primary/40 font-label text-[10px] text-light-on-primary cursor-pointer"
              >
                {t.teamDiscussion.followUpPm}
              </button>
              <button
                type="button"
                onClick={() => handleFollowUpFromMeeting('developer')}
                className="px-2 py-1 bg-light-primary hover:bg-light-primary-container border border-light-inverse-primary/40 font-label text-[10px] text-light-on-primary cursor-pointer"
              >
                {t.teamDiscussion.followUpDev}
              </button>
              <button
                type="button"
                onClick={() => handleFollowUpFromMeeting('qa')}
                className="px-2 py-1 bg-light-primary hover:bg-light-primary-container border border-light-inverse-primary/40 font-label text-[10px] text-light-on-primary cursor-pointer"
              >
                {t.teamDiscussion.followUpQa}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Role Tabs for Chat */}
      <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow overflow-hidden flex flex-col h-[480px]">
        {/* Role Selector Header */}
        <div className="bg-light-surface-container-low border-b border-light-outline-variant p-2.5 flex items-center justify-between">
          <div className="flex items-center gap-1.5 flex-wrap">
            <button
              type="button"
              onClick={() => setActiveRole('pm')}
              className={`flex items-center gap-1.5 px-3 py-1.5 font-label text-[11px] border transition-colors cursor-pointer ${
                activeRole === 'pm'
                  ? 'bg-light-secondary-container text-light-on-secondary-container border-light-outline-variant'
                  : 'bg-transparent border-transparent text-light-on-surface-variant hover:text-light-on-surface'
              }`}
            >
              <Briefcase className="w-3.5 h-3.5 text-light-primary" />
              <span>{t.teamDiscussion.rolePmShort}</span>
            </button>

            <button
              type="button"
              onClick={() => setActiveRole('developer')}
              className={`flex items-center gap-1.5 px-3 py-1.5 font-label text-[11px] border transition-colors cursor-pointer ${
                activeRole === 'developer'
                  ? 'bg-light-secondary-container text-light-on-secondary-container border-light-outline-variant'
                  : 'bg-transparent border-transparent text-light-on-surface-variant hover:text-light-on-surface'
              }`}
            >
              <Code className="w-3.5 h-3.5 text-light-primary" />
              <span>{t.teamDiscussion.roleDev}</span>
            </button>

            <button
              type="button"
              onClick={() => setActiveRole('qa')}
              className={`flex items-center gap-1.5 px-3 py-1.5 font-label text-[11px] border transition-colors cursor-pointer ${
                activeRole === 'qa'
                  ? 'bg-light-secondary-container text-light-on-secondary-container border-light-outline-variant'
                  : 'bg-transparent border-transparent text-light-on-surface-variant hover:text-light-on-surface'
              }`}
            >
              <Shield className="w-3.5 h-3.5 text-light-primary" />
              <span>{t.teamDiscussion.roleQa}</span>
            </button>
          </div>

          <span className="text-[11px] text-light-on-surface-variant font-code hidden sm:inline">
            {t.teamDiscussion.personaLabel} {activeRole.toUpperCase()}
          </span>
        </div>

        {/* Active Role Skills Bar */}
        <div className="px-3 py-1.5 bg-light-surface-container border-b border-light-outline-variant flex items-center gap-1.5 flex-wrap">
          <span className="text-[10px] font-label text-light-primary uppercase">{t.teamDiscussion.skillsLabel}</span>
          {ROLE_SKILLS_MAP[activeRole].map((skill) => (
            <span
              key={skill}
              className="px-2 py-0.5 bg-light-surface-container-lowest border border-light-outline-variant font-code text-[10px] text-light-on-surface"
            >
              {skill}
            </span>
          ))}
        </div>

        {/* Chat History Box */}
        <div className="flex-1 p-4 overflow-y-auto space-y-3 bg-light-surface pixel-checker">
          {messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center text-light-on-surface-variant text-xs space-y-1">
              <Bot className="w-8 h-8 text-light-on-surface-variant/50 mb-1" />
              <p className="font-title font-bold text-light-on-surface">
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
                  <span className="text-[10px] text-light-on-surface-variant font-code mb-0.5 px-1">
                    {m.senderName} • {m.timestamp}
                  </span>
                  <div
                    className={`max-w-[80%] px-3.5 py-2.5 text-xs leading-relaxed border border-light-outline-variant ${
                      isMe
                        ? 'bg-light-primary text-light-on-primary pixel-shadow'
                        : 'bg-light-surface-container-lowest text-light-on-surface pixel-shadow'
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
        <form onSubmit={handleSendMessage} className="p-3 bg-light-surface-container-low border-t border-light-outline-variant flex gap-2">
          <input
            type="text"
            value={inputMessage}
            onChange={(e) => setInputMessage(e.target.value)}
            placeholder={t.teamDiscussion.inputPlaceholder.replace('{role}', getRoleDisplayName(activeRole))}
            disabled={isSending}
            className="flex-1 text-xs p-2.5 bg-light-surface-container-lowest border border-light-outline-variant focus:outline-none focus:border-light-primary font-body text-light-on-surface"
          />
          <button
            type="submit"
            disabled={!inputMessage.trim() || isSending}
            className="inline-flex items-center gap-1.5 bg-light-primary hover:bg-light-primary-container text-light-on-primary border border-light-outline-variant pixel-shadow px-4 py-2 font-label text-[11px] transition-colors cursor-pointer disabled:opacity-40"
          >
            {isSending ? <RotateCw className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
            <span>{t.teamDiscussion.sendBtn}</span>
          </button>
        </form>
      </div>
    </div>
  );
};
