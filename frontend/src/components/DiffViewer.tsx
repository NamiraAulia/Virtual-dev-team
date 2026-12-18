import React, { useState } from 'react';
import ReactDiffViewer, { DiffMethod } from 'react-diff-viewer-continued';
import { FileCode } from 'lucide-react';
import type { PatchRecord, PatchAction } from '../types';
import { useLanguage } from '../context/LanguageContext';

interface DiffViewerProps {
  patches: PatchRecord[];
  taskTitle?: string;
}

export const DiffViewer: React.FC<DiffViewerProps> = ({ patches }) => {
  const { t, format } = useLanguage();
  const [isSplitView, setIsSplitView] = useState(true);
  const [activeFileIndex, setActiveFileIndex] = useState(0);

  const allActions: PatchAction[] = patches.flatMap((p) => {
    if (p.actions && p.actions.length > 0) return p.actions;
    if (p.file_path && p.search_block) {
      return [
        {
          file_path: p.file_path,
          search_block: p.search_block,
          replace_block: p.replace_block,
          explanation: p.explanation || '',
        },
      ];
    }
    return [];
  });

  if (allActions.length === 0) {
    return (
      <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow overflow-hidden">
        <div className="p-3.5 border-b border-light-outline-variant flex items-center justify-between bg-light-surface-container-low">
          <div className="flex items-center gap-2">
            <FileCode className="w-4 h-4 text-light-on-surface-variant" />
            <span className="font-headline text-xs text-light-on-surface">
              {t.diffViewer.noPatchTitle}
            </span>
          </div>
          <span className="font-code text-[10px] text-light-on-surface-variant">0 patch</span>
        </div>
        <div className="p-8 text-center">
          <FileCode className="w-8 h-8 text-light-on-surface-variant/50 mx-auto mb-2.5" />
          <p className="font-title font-bold text-xs text-light-on-surface mb-1">
            {t.diffViewer.noPatchTitle}
          </p>
          <p className="font-body text-xs text-light-on-surface-variant max-w-md mx-auto leading-relaxed">
            {t.diffViewer.noPatchDesc}
          </p>
        </div>
      </div>
    );
  }

  const currentAction = allActions[activeFileIndex] || allActions[0];

  return (
    <div className="bg-light-surface-container-lowest border border-light-outline-variant pixel-shadow overflow-hidden">
      {/* File Tabs & View Mode Switcher */}
      <div className="p-3 border-b border-light-outline-variant flex items-center justify-between bg-light-surface-container-low flex-wrap gap-2">
        <div className="flex items-center gap-1.5 overflow-x-auto max-w-full">
          {allActions.map((action, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => setActiveFileIndex(idx)}
              className={`flex items-center gap-2 px-3 py-1.5 text-xs font-code transition-colors cursor-pointer border ${
                activeFileIndex === idx
                  ? 'bg-light-secondary-container text-light-on-secondary-container font-bold border-light-outline-variant'
                  : 'bg-light-surface-container-lowest text-light-on-surface-variant hover:text-light-on-surface border-transparent hover:border-light-outline-variant'
              }`}
            >
              <FileCode className="w-3.5 h-3.5 text-light-primary" />
              <span>{action.file_path.split('/').pop() || action.file_path}</span>
              <span className="text-[10px] text-on-success-container font-bold bg-success-container px-1 border border-light-outline-variant">
                +mod
              </span>
            </button>
          ))}
        </div>

        <div className="flex items-center gap-1 bg-light-surface-container p-0.5 border border-light-outline-variant font-label text-[10px]">
          <button
            type="button"
            onClick={() => setIsSplitView(false)}
            className={`px-2.5 py-1 transition-colors cursor-pointer ${
              !isSplitView
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:text-light-on-surface'
            }`}
          >
            {t.diffViewer.unified}
          </button>
          <button
            type="button"
            onClick={() => setIsSplitView(true)}
            className={`px-2.5 py-1 transition-colors cursor-pointer ${
              isSplitView
                ? 'bg-light-primary text-light-on-primary'
                : 'text-light-on-surface-variant hover:text-light-on-surface'
            }`}
          >
            {t.diffViewer.splitView}
          </button>
        </div>
      </div>

      {/* Subheader */}
      <div className="px-4 py-2 bg-light-surface-container border-b border-light-outline-variant flex items-center justify-between text-[11px] font-code text-light-on-surface-variant">
        <span className="flex items-center gap-1.5">
          <span className="w-2 h-2 bg-light-error" />
          {t.diffViewer.headOriginal}
        </span>
        <span className="flex items-center gap-1.5 font-bold text-light-primary">
          <span className="w-2 h-2 bg-success" />
          {t.diffViewer.aiSynthesizedPatch}
        </span>
      </div>

      {/* Diff Content View */}
      <div className="diff-viewer-wrapper overflow-x-auto max-h-[480px]">
        <ReactDiffViewer
          oldValue={currentAction.search_block}
          newValue={currentAction.replace_block}
          splitView={isSplitView}
          useDarkTheme={false}
          compareMethod={DiffMethod.WORDS}
          styles={{
            variables: {
              light: {
                diffViewerBackground: '#FFFDF7',
                diffViewerColor: '#2B2118',
                addedBackground: '#E2F2E9',
                addedColor: '#183D2A',
                removedBackground: '#FCE6E3',
                removedColor: '#7A1F14',
                wordAddedBackground: '#B9E2CC',
                wordRemovedBackground: '#F7C2BB',
                addedGutterBackground: '#CFEAD9',
                removedGutterBackground: '#F9D4CF',
                gutterBackground: '#F6F0E2',
                gutterBackgroundDark: '#EDE5D2',
                highlightBackground: '#FBF0D4',
                highlightGutterBackground: '#F5E4B8',
              },
            },
            line: {
              fontSize: '12px',
              lineHeight: '20px',
              fontFamily: '"Space Mono", monospace',
            },
          }}
        />
      </div>

      {/* Real Patch Summary Strip */}
      <div className="p-3 bg-light-surface-container-low border-t border-light-outline-variant flex items-center justify-between flex-wrap gap-2 text-xs font-code text-light-on-surface-variant">
        <span>{format(t.diffViewer.patchCount, { count: allActions.length })}</span>
        <span className="truncate max-w-md text-light-on-surface">
          {currentAction.explanation}
        </span>
      </div>
    </div>
  );
};
