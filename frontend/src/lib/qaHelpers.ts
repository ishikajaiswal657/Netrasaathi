import { AskQuestionResponse, ExplanationBlock } from './types';

export interface AnswerDisplayState {
  isVerified: boolean;
  badgeLabel: string;
  pageNumbers: number[];
  spokenText: string;
  ariaAnnouncement: string;
}

/**
 * Generates contextual Q&A prompt chips strictly from the active page's blocks and types,
 * so every chip resolves to a grounded answer.
 */
export function generateSampleQuestions(
  blocks: ExplanationBlock[] = [],
  pageNumber?: number
): string[] {
  if (!blocks || blocks.length === 0) {
    return ['Summarize this page'];
  }

  const suggestions: string[] = [];
  const pageLabel = pageNumber ? `page ${pageNumber}` : 'this page';
  suggestions.push(`Summarize the core concepts on ${pageLabel}.`);

  const titledBlock = blocks.find((b) => b.title && b.title.trim().length > 0);
  if (titledBlock && titledBlock.title) {
    const cleanTitle = titledBlock.title.trim();
    const shortTitle = cleanTitle.length > 52 ? `${cleanTitle.slice(0, 49).trim()}...` : cleanTitle;
    suggestions.push(`Explain ${shortTitle}.`);
  } else {
    const firstOrder = blocks[0]?.order_index ?? 1;
    suggestions.push(`Explain block ${firstOrder} again.`);
  }

  const blockTypes = new Set(blocks.map((b) => b.block_type));
  if (blockTypes.has('flowchart')) {
    suggestions.push('Explain the flowchart on this page.');
  }
  if (blockTypes.has('graph')) {
    suggestions.push('What do the axes and trends represent in this chart?');
  }
  if (blockTypes.has('formula')) {
    suggestions.push('What is the practical meaning of this formula?');
  }
  if (suggestions.length < 4 && blockTypes.has('diagram')) {
    suggestions.push('Explain the diagram on this page.');
  }
  if (suggestions.length < 4 && blockTypes.has('table')) {
    suggestions.push('Summarize the table on this page.');
  }

  return suggestions.slice(0, 4);
}

/**
 * Computes consistent UI badge, citation chip, aria-live announcement, and speech text
 * from an AskQuestionResponse. Only verified, cited answers show "Verified Answer".
 */
export function formatAnswerDisplayState(res: AskQuestionResponse): AnswerDisplayState {
  const citations = Array.isArray(res.citations) ? res.citations : [];
  const isVerified = Boolean(res.grounded && citations.length > 0);
  const pageNumbers = isVerified
    ? Array.from(new Set(citations.map((c) => c.page))).sort((a, b) => a - b)
    : [];

  let badgeLabel = 'Verified Answer';
  if (!isVerified) {
    if (res.reason === 'no_processed_content') {
      badgeLabel = 'No processed content';
    } else if (
      res.reason === 'block_not_found' ||
      res.reason === 'page_not_found' ||
      res.reason === 'block_type_not_found'
    ) {
      badgeLabel = 'Section not found';
    } else {
      badgeLabel = 'Not found in your document';
    }
  }

  const spokenText = isVerified
    ? `${res.answer}${pageNumbers.length > 0 ? ` Found on Page ${pageNumbers.join(', ')}.` : ''}`
    : res.answer;

  const ariaAnnouncement = isVerified
    ? `Verified Answer: ${spokenText}`
    : `${badgeLabel}: ${spokenText}`;

  return {
    isVerified,
    badgeLabel,
    pageNumbers,
    spokenText,
    ariaAnnouncement,
  };
}
