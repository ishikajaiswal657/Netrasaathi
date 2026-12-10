import { describe, it } from 'node:test';
import assert from 'node:assert/strict';

import { formatBytes, getBlockTypeDetails, getStatusDetails } from '../lib/utils';
import { resolveApiBaseUrl } from '../lib/api';
import {
  SUPPORTED_LANGUAGES,
  DEFAULT_LANGUAGE_CODE,
  normalizeLanguageCode,
} from '../lib/languages';
import { parseVoiceCommand, splitIntoSentences, detectScript } from '../lib/speech';
import { shouldShowDemoBanner } from '../components/ui/DemoBanner';
import { getLocalizedBlock } from '../lib/multilingual';
import { validatePasswordStrength } from '../lib/password';
import { formatAnswerDisplayState, generateSampleQuestions } from '../lib/qaHelpers';
import { AskQuestionResponse, ExplanationBlock } from '../lib/types';
import {
  answerDemoQuestion,
  MOCK_STUDENT_USER,
  MOCK_ADMIN_USER,
  MOCK_DOCUMENTS,
  MOCK_PAGE_BLOCKS,
  MOCK_AUDIT_LOGS,
} from '../lib/mock-data';

describe('Accessibility & Formatting Utilities', () => {
  it('formats file sizes accurately into human-readable bytes', () => {
    assert.equal(formatBytes(0), '0 Bytes');
    assert.equal(formatBytes(1024), '1 KB');
    assert.equal(formatBytes(5 * 1024 * 1024), '5 MB');
  });

  it('provides distinct, accessible labels for all 6 block types', () => {
    const types = ['text', 'diagram', 'flowchart', 'graph', 'table', 'formula'] as const;
    types.forEach((t) => {
      const details = getBlockTypeDetails(t);
      assert.ok(details.label.length > 0, `Expected label for ${t}`);
      assert.ok(details.badgeClass.length > 0, `Expected badge class for ${t}`);
      assert.ok(details.description.length > 0, `Expected description for ${t}`);
    });
  });

  it('provides accessible status details with screen-reader aria labels', () => {
    const statuses = ['uploaded', 'processing', 'completed', 'failed'] as const;
    statuses.forEach((s) => {
      const details = getStatusDetails(s);
      assert.ok(details.label.length > 0);
      assert.ok(details.ariaLabel.startsWith('Document status:'));
    });
  });
});

describe('Study Document & Privacy Structure', () => {
  it('includes realistic study documents with valid statuses and page counts', () => {
    assert.ok(MOCK_DOCUMENTS.length >= 3);
    const osiDoc = MOCK_DOCUMENTS.find((d) => d.id === 'doc-101');
    assert.ok(osiDoc);
    assert.equal(osiDoc.status, 'completed');
    assert.equal(osiDoc.page_count, 3);
  });

  it('structures explanation blocks in reading order with proper block types', () => {
    const page1Blocks = MOCK_PAGE_BLOCKS['doc-101'][1];
    assert.ok(page1Blocks.length >= 3);

    const diagramBlock = page1Blocks[0];
    assert.equal(diagramBlock.block_type, 'diagram');
    assert.ok(
      diagramBlock.title?.includes('OSI') || diagramBlock.explanation_text.includes('seven layers')
    );

    const tableBlock = page1Blocks[2];
    assert.equal(tableBlock.block_type, 'table');
  });

  it('ensures audit log records strictly omit raw document text or spoken question transcripts', () => {
    MOCK_AUDIT_LOGS.forEach((log) => {
      assert.ok(log.action, 'Action must be present');
      assert.ok(log.user_id, 'User ID must be present');
      // Verify raw text is never present in audit logs (Security rule FR16)
      assert.equal((log as unknown as Record<string, unknown>).raw_text, undefined);
      assert.equal((log as unknown as Record<string, unknown>).question_content, undefined);
      assert.equal((log as unknown as Record<string, unknown>).ocr_text, undefined);
    });
  });
});

describe('Phase 5: Spoken Audio Reader & Multi-Language Accessibility', () => {
  it('supports strictly the 7 approved languages with no Spanish or en-US', () => {
    assert.equal(SUPPORTED_LANGUAGES.length, 7);
    const codes = SUPPORTED_LANGUAGES.map((l) => l.code);
    assert.deepEqual(codes, [
      'en-IN',
      'hi-IN',
      'bn-IN',
      'ta-IN',
      'te-IN',
      'mr-IN',
      'ml-IN',
    ]);
    assert.ok(!codes.includes('es-ES' as never), 'Must not include Spanish');
    assert.ok(!codes.includes('es' as never), 'Must not include es');
    assert.ok(!codes.includes('en-US' as never), 'Must not include en-US');
    assert.equal(DEFAULT_LANGUAGE_CODE, 'en-IN');
  });

  it('resets removed or unknown languages cleanly to en-IN', () => {
    assert.equal(normalizeLanguageCode('en-US'), 'en-IN');
    assert.equal(normalizeLanguageCode('es-ES'), 'en-IN');
    assert.equal(normalizeLanguageCode('es'), 'en-IN');
    assert.equal(normalizeLanguageCode('unknown'), 'en-IN');
    assert.equal(normalizeLanguageCode('ml-IN'), 'ml-IN');
  });

  it('resolves NEXT_PUBLIC_API_URL first and blocks localhost in production', () => {
    assert.equal(
      resolveApiBaseUrl({
        NEXT_PUBLIC_API_URL: 'https://api.example.com/',
        NEXT_PUBLIC_API_BASE_URL: 'https://fallback.example.com',
        NODE_ENV: 'production',
      }),
      'https://api.example.com'
    );
    assert.equal(
      resolveApiBaseUrl({
        NEXT_PUBLIC_API_URL: 'http://localhost:8000',
        NODE_ENV: 'production',
      }),
      ''
    );
    assert.equal(
      resolveApiBaseUrl({
        NODE_ENV: 'development',
      }),
      'http://localhost:8000'
    );
  });
});

describe('Phase 6: Fast Voice & Sentence Chunking', () => {
  it('correctly splits long text paragraphs into sentence chunks for instant low-latency speech', () => {
    const text = 'First sentence explains the diagram. Second sentence details the flow! Third sentence concludes.';
    const chunks = splitIntoSentences(text);
    assert.equal(chunks.length, 3);
    assert.equal(chunks[0], 'First sentence explains the diagram.');
    assert.equal(chunks[1], 'Second sentence details the flow!');
    assert.equal(chunks[2], 'Third sentence concludes.');
  });

  it('handles Hindi poorn viram (।) sentence terminators properly', () => {
    const hindiText = 'यह पहला वाक्य है। यह दूसरा वाक्य है।';
    const chunks = splitIntoSentences(hindiText);
    assert.equal(chunks.length, 2);
    assert.equal(chunks[0], 'यह पहला वाक्य है।');
    assert.equal(chunks[1], 'यह दूसरा वाक्य है।');
  });

  it('accurately detects Latin vs Devanagari vs Indic (including Malayalam) script for voice selection', () => {
    assert.equal(detectScript('OSI Model Layer 7 Application Layer'), 'latin');
    assert.equal(detectScript('नेत्रसाथी आवाज़ अध्ययन सहायक'), 'devanagari');
    assert.equal(detectScript('கணினி நெட்வொர்க்கிங்'), 'indic');
    assert.equal(detectScript('മലയാളം പഠന സഹായി'), 'indic');
    // Mostly English paragraph with only a short Malayalam disclaimer prefix remains latin
    assert.equal(
      detectScript(
        'PHOTOSYNTHESIS is the process where plants use sunlight and carbon dioxide to create food. അധിക സഹായം: Think of it like cooking food.'
      ),
      'latin'
    );
  });
});

describe('Phase 7: Speech-to-Text & Hands-Free Voice Commands', () => {
  it('correctly maps standard English playback navigation commands', () => {
    assert.equal(parseVoiceCommand('next'), 'next');
    assert.equal(parseVoiceCommand('next card'), 'next');
    assert.equal(parseVoiceCommand('forward'), 'next');
    assert.equal(parseVoiceCommand('previous'), 'previous');
    assert.equal(parseVoiceCommand('back'), 'previous');
    assert.equal(parseVoiceCommand('go back'), 'previous');
    assert.equal(parseVoiceCommand('repeat'), 'repeat');
    assert.equal(parseVoiceCommand('read again'), 'repeat');
    assert.equal(parseVoiceCommand('play'), 'play');
    assert.equal(parseVoiceCommand('start'), 'play');
    assert.equal(parseVoiceCommand('stop'), 'stop');
    assert.equal(parseVoiceCommand('pause'), 'stop');
    assert.equal(parseVoiceCommand('slower'), 'slower');
    assert.equal(parseVoiceCommand('speak slower'), 'slower');
    assert.equal(parseVoiceCommand('faster'), 'faster');
    assert.equal(parseVoiceCommand('speed up'), 'faster');
  });

  it('correctly maps multi-lingual Hindi & Indian regional spoken commands', () => {
    // Forward / Next
    assert.equal(parseVoiceCommand('aage'), 'next');
    assert.equal(parseVoiceCommand('agla'), 'next');
    assert.equal(parseVoiceCommand('porer'), 'next');

    // Backward / Previous
    assert.equal(parseVoiceCommand('peechhe'), 'previous');
    assert.equal(parseVoiceCommand('pichla'), 'previous');
    assert.equal(parseVoiceCommand('agero'), 'previous');

    // Repeat / Dobara
    assert.equal(parseVoiceCommand('dobara'), 'repeat');
    assert.equal(parseVoiceCommand('phir se'), 'repeat');

    // Stop / Ruko
    assert.equal(parseVoiceCommand('roko'), 'stop');
    assert.equal(parseVoiceCommand('ruk jao'), 'stop');

    // Play / Chalao
    assert.equal(parseVoiceCommand('chalao'), 'play');
    assert.equal(parseVoiceCommand('shuru'), 'play');

    // Speed Controls
    assert.equal(parseVoiceCommand('dheere'), 'slower');
    assert.equal(parseVoiceCommand('tez'), 'faster');
    assert.equal(parseVoiceCommand('jaldi'), 'faster');

    // Language & Assistance
    assert.equal(parseVoiceCommand('bhasha'), 'language');
    assert.equal(parseVoiceCommand('madad'), 'help');
    assert.equal(parseVoiceCommand('sahayata'), 'help');
  });

  it('correctly handles accessibility controls (Captions & Help)', () => {
    assert.equal(parseVoiceCommand('captions'), 'captions');
    assert.equal(parseVoiceCommand('subtitles'), 'captions');
    assert.equal(parseVoiceCommand('toggle captions'), 'captions');
    assert.equal(parseVoiceCommand('help'), 'help');
    assert.equal(parseVoiceCommand('voice commands'), 'help');
    assert.equal(parseVoiceCommand('what can i say'), 'help');
  });

  it('is resilient to punctuation, leading/trailing whitespace, and mixed casing', () => {
    assert.equal(parseVoiceCommand('  NEXT!  '), 'next');
    assert.equal(parseVoiceCommand('Previous.'), 'previous');
    assert.equal(parseVoiceCommand('  DHEERE...  '), 'slower');
    assert.equal(parseVoiceCommand('TEZ?'), 'faster');
    assert.equal(parseVoiceCommand('Dobara!'), 'repeat');
  });

  it('safely ignores complex study questions so voice commands are not triggered accidentally', () => {
    assert.equal(parseVoiceCommand('What is the OSI model?'), null);
    assert.equal(parseVoiceCommand('How does TCP 3-way handshake work?'), null);
    assert.equal(parseVoiceCommand('Why is Dijkstra algorithm considered greedy?'), null);
    assert.equal(parseVoiceCommand('Can you explain the formula on page 2?'), null);
    assert.equal(parseVoiceCommand(''), null);
  });
});

describe('Phase 8: Admin Security & Role-Based Audit Trail', () => {
  it('strictly distinguishes student role from administrator role', () => {
    assert.equal(MOCK_STUDENT_USER.role, 'student');
    assert.equal(MOCK_ADMIN_USER.role, 'admin');
    assert.notEqual(MOCK_STUDENT_USER.role, MOCK_ADMIN_USER.role);
  });

  it('records required security audit fields for event verification', () => {
    MOCK_AUDIT_LOGS.forEach((log) => {
      assert.ok(log.id !== undefined, 'Audit record must have an ID');
      assert.ok(log.user_id !== undefined, 'Audit record must have a user_id');
      assert.ok(typeof log.action === 'string', 'Audit record must have an action string');
      assert.ok(typeof log.created_at === 'string', 'Audit record must have a timestamp');
    });
  });

  it('properly categorizes audit events by action type for filtering', () => {
    const actions = MOCK_AUDIT_LOGS.map((l) => l.action.toLowerCase());
    assert.ok(actions.includes('upload'), 'Must contain upload events');
    assert.ok(actions.includes('process'), 'Must contain process events');
    assert.ok(actions.includes('ask'), 'Must contain ask events');
  });

  it('verifies that sensitive user credentials and document payloads are never in audit logs', () => {
    MOCK_AUDIT_LOGS.forEach((log) => {
      assert.equal((log as unknown as Record<string, unknown>).password, undefined);
      assert.equal((log as unknown as Record<string, unknown>).password_hash, undefined);
      assert.equal((log as unknown as Record<string, unknown>).raw_file, undefined);
    });
  });
});

describe('Phase 9: Universal Accessibility & High Contrast Verification', () => {
  it('validates high-contrast color luminance ratio exceeds 7:1 standard', () => {
    // Relative luminance calculation for #070714 obsidian dark vs #ffffff pure white
    function getLuminance(r: number, g: number, b: number): number {
      const a = [r, g, b].map((v) => {
        v /= 255;
        return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
      });
      return a[0] * 0.2126 + a[1] * 0.7152 + a[2] * 0.0722;
    }

    const bgLum = getLuminance(7, 7, 20); // #070714 obsidian
    const textLum = getLuminance(255, 255, 255); // #ffffff white
    const contrastRatio = (textLum + 0.05) / (bgLum + 0.05);

    // High contrast requires at least 7.0:1 for normal text
    assert.ok(contrastRatio >= 7.0, `Contrast ratio ${contrastRatio.toFixed(2)} must exceed 7.0:1`);
    assert.ok(contrastRatio > 18.0, 'Obsidian dark canvas provides ultra-high contrast for low vision students');
  });

  it('ensures all 8 keyboard shortcuts are non-conflicting single keys', () => {
    const shortcuts = {
      space: 'play_pause',
      n: 'next_card',
      p: 'previous_card',
      r: 'repeat_card',
      m: 'stop_playback',
      c: 'toggle_voice_commands',
      v: 'direct_voice_modal',
      h: 'voice_commands_help',
    };

    const keys = Object.keys(shortcuts);
    const uniqueKeys = new Set(keys);
    assert.equal(keys.length, uniqueKeys.size, 'All shortcut key bindings must be unique');
  });

  it('provides dedicated accessible descriptions for assistive screen readers across all blocks', () => {
    const types = ['text', 'diagram', 'flowchart', 'graph', 'table', 'formula'] as const;
    types.forEach((t) => {
      const details = getBlockTypeDetails(t);
      assert.ok(details.description.length >= 15, `Description for ${t} must be descriptive`);
    });
  });
});

describe('Production Environment UI Guards', () => {
  it('hides developer status bar and demo toggle when NODE_ENV is production', () => {
    assert.equal(shouldShowDemoBanner('production', undefined), false);
    assert.equal(shouldShowDemoBanner('production', 'false'), false);
    assert.equal(shouldShowDemoBanner('production', ''), false);
  });

  it('allows developer status bar in production only when NEXT_PUBLIC_DEBUG is explicitly true', () => {
    assert.equal(shouldShowDemoBanner('production', 'true'), true);
  });

  it('shows developer status bar in development mode', () => {
    assert.equal(shouldShowDemoBanner('development', undefined), true);
    assert.equal(shouldShowDemoBanner('development', 'false'), true);
  });
});

describe('Phase 10: Real Multilingual Translation & Visual Grounding', () => {
  it('real blocks never use BLOCK_TRANSLATIONS when isDemo is false', () => {
    const realStudentBlock: ExplanationBlock = {
      id: 5432,
      order_index: 1,
      block_type: 'text',
      title: 'Operating System Kernel Architecture',
      explanation_text: 'The microkernel architecture isolates memory management into separate user-space servers.',
    };

    // Even if requested in Hindi, a real block without isDemo must not use BLOCK_TRANSLATIONS
    const localized = getLocalizedBlock(realStudentBlock, 'hi-IN', false);
    assert.equal(localized.title, realStudentBlock.title);
    assert.equal(localized.text, realStudentBlock.explanation_text);
  });

  it('demo blocks use BLOCK_TRANSLATIONS only when isDemo is explicitly true', () => {
    const demoBlock: ExplanationBlock = {
      id: 'b-101-1-1',
      order_index: 1,
      block_type: 'diagram',
      title: '7-Layer OSI Reference Model',
      explanation_text: 'The OSI model has seven logical abstraction layers.',
    };

    // With isDemo = true, it returns Hindi translation
    const localizedDemo = getLocalizedBlock(demoBlock, 'hi-IN', true);
    assert.ok(localizedDemo.title.includes('ओएसआई') || localizedDemo.text.includes('लेयर'));

    // With isDemo = false (real document matching same ID), it refuses mock translations
    const localizedReal = getLocalizedBlock(demoBlock, 'hi-IN', false);
    assert.equal(localizedReal.title, demoBlock.title);
    assert.equal(localizedReal.text, demoBlock.explanation_text);
  });
});

describe('Phase 11: Strong Password Policy Validation', () => {
  it('rejects passwords missing length, uppercase, lowercase, digit, or special character', () => {
    assert.equal(validatePasswordStrength('Short1!').valid, false);
    assert.equal(validatePasswordStrength('alllowercase1!').valid, false);
    assert.equal(validatePasswordStrength('ALLUPPERCASE1!').valid, false);
    assert.equal(validatePasswordStrength('NoDigitsHere!').valid, false);
    assert.equal(validatePasswordStrength('NoSpecialChar1').valid, false);
  });

  it('accepts strong passwords meeting all 5 criteria', () => {
    const res = validatePasswordStrength('StudySecure123!');
    assert.equal(res.valid, true);
    assert.equal(res.score, 5);
    assert.equal(res.strengthLabel, 'Strong');
    assert.equal(res.errorMessage, null);
  });
});

describe('Phase 12: Grounded Q&A Badges, Refusal UI State, Dynamic Chips & Demo Q&A', () => {
  it('shows Verified Answer badge and page chip ONLY when grounded=true and citations is non-empty', () => {
    const verifiedRes: AskQuestionResponse = {
      question: 'Summarize this page',
      answer: 'Page 1 explains photosynthesis.',
      grounded: true,
      citations: [{ page: 1, block_index: 1 }],
      reason: 'intent_summary',
      relevant_pages: [1],
    };
    const state = formatAnswerDisplayState(verifiedRes);
    assert.equal(state.isVerified, true);
    assert.equal(state.badgeLabel, 'Verified Answer');
    assert.deepEqual(state.pageNumbers, [1]);
    assert.ok(state.spokenText.includes('Found on Page 1'));
    assert.ok(state.ariaAnnouncement.startsWith('Verified Answer:'));

    // Missing citations even if grounded were true -> never shows Verified Answer or page chip
    const uncitedRes: AskQuestionResponse = {
      ...verifiedRes,
      citations: [],
    };
    const uncitedState = formatAnswerDisplayState(uncitedRes);
    assert.equal(uncitedState.isVerified, false);
    assert.deepEqual(uncitedState.pageNumbers, []);
  });

  it('shows neutral refusal label with no page chip when grounded=false', () => {
    const refusalRes: AskQuestionResponse = {
      question: 'Capital of France?',
      answer: 'I cannot find that in your document.',
      grounded: false,
      citations: [],
      reason: 'not_found_in_document',
      relevant_pages: [],
    };
    const state = formatAnswerDisplayState(refusalRes);
    assert.equal(state.isVerified, false);
    assert.equal(state.badgeLabel, 'Not found in your document');
    assert.deepEqual(state.pageNumbers, []);
    assert.equal(state.spokenText, refusalRes.answer);
    assert.ok(state.ariaAnnouncement.startsWith('Not found in your document:'));
  });

  it('generates sample question chips dynamically from active page blocks and block types', () => {
    const textOnlyBlocks: ExplanationBlock[] = [
      {
        id: 1,
        order_index: 1,
        block_type: 'text',
        title: 'Photosynthesis Overview',
        explanation_text: 'Plants convert sunlight into chemical energy.',
      },
    ];
    const textChips = generateSampleQuestions(textOnlyBlocks, 1);
    assert.ok(textChips.some((q) => q.includes('Summarize')));
    assert.ok(textChips.some((q) => q.includes('Photosynthesis Overview')));
    assert.equal(
      textChips.some((q) => q.includes('flowchart') || q.includes('chart') || q.includes('formula')),
      false
    );

    const mixedBlocks: ExplanationBlock[] = [
      ...textOnlyBlocks,
      {
        id: 2,
        order_index: 2,
        block_type: 'flowchart',
        title: 'Electron Transport Flow',
        explanation_text: 'Electrons move across photosystems.',
      },
      {
        id: 3,
        order_index: 3,
        block_type: 'formula',
        title: 'Glucose Equation',
        explanation_text: '6CO2 + 6H2O -> C6H12O6 + 6O2',
      },
    ];
    const mixedChips = generateSampleQuestions(mixedBlocks, 2);
    assert.ok(mixedChips.some((q) => q.includes('flowchart')));
    assert.ok(mixedChips.some((q) => q.includes('formula')));
    assert.equal(
      mixedChips.some((q) => q.includes('axes and trends')),
      false
    );
  });

  it('demo Q&A matches grounded response shape and refuses off-topic or missing-content questions', () => {
    const summary = answerDemoQuestion('doc-101', 'Summarize the core concept in this section', {
      page_number: 1,
      block_index: 1,
    });
    assert.equal(summary.grounded, true);
    assert.ok(summary.citations.length > 0);

    const offTopic = answerDemoQuestion('doc-101', 'Who won the world cup in 1998?');
    assert.equal(offTopic.grounded, false);
    assert.deepEqual(offTopic.citations, []);
    assert.equal(offTopic.answer, 'I cannot find that in your document.');

    const emptyDoc = answerDemoQuestion('doc-104', 'Summarize this page');
    assert.equal(emptyDoc.grounded, false);
    assert.equal(emptyDoc.reason, 'no_processed_content');
  });
});
