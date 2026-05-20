import type { ChatMessage, LessonBlock } from '../types';
import { MermaidDiagram } from './MermaidDiagram';
import { CodeBlock } from './CodeBlock';
import { ManimPlayer } from './ManimPlayer';
import ReactMarkdown from 'react-markdown';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import 'katex/dist/katex.min.css';
import './MessageBubble.css';

interface MessageBubbleProps {
  message: ChatMessage;
}

const preprocessMath = (content: string) => {
  if (!content) return content;
  return content
    .replace(/\\\[/g, '$$$$')
    .replace(/\\\]/g, '$$$$')
    .replace(/\\\(/g, '$')
    .replace(/\\\)/g, '$');
};

/**
 * Renders a single block based on its type.
 */
function BlockRenderer({ block }: { block: LessonBlock }) {
  switch (block.type) {
    case 'TEXT':
      return (
        <div className="message-bubble__text-block">
          <ReactMarkdown
            remarkPlugins={[remarkMath]}
            rehypePlugins={[rehypeKatex]}
            components={{ p: ({ node, ...props }) => <p className="message-bubble__content" {...props} /> }}
          >
            {preprocessMath(block.content)}
          </ReactMarkdown>
        </div>
      );
    case 'MANIM':
      return (
        <div className="message-bubble__manim">
          <ManimPlayer code={block.content} />
          <details style={{ marginTop: '0.5rem' }}>
            <summary style={{ cursor: 'pointer', fontSize: '0.8rem', color: 'var(--text)' }}>
              View source code
            </summary>
            <CodeBlock code={block.content} language="typescript" />
          </details>
        </div>
      );
    case 'DIAGRAM':
      return <MermaidDiagram code={block.content} />;
    default:
      return <p className="message-bubble__content">{block.content}</p>;
  }
}

/**
 * Renders a single chat message.
 * When the message has structured blocks, renders each block sequentially.
 * Falls back to plain text content for user messages or legacy format.
 */
export function MessageBubble({ message }: MessageBubbleProps) {
  const roleClass = `message-bubble--${message.role}`;
  const errorClass = message.isError ? 'message-bubble--error' : '';
  const hasBlocks = Array.isArray(message.blocks) && message.blocks.length > 0;

  if (message.role === 'bot') {
    console.log('[MessageBubble] hasBlocks:', hasBlocks, 'blocks:', message.blocks);
  }

  const formatTimestamp = (date: Date): string => {
    return new Date(date).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
    });
  };

  return (
    <div className={`message-bubble ${roleClass} ${errorClass}`.trim()}>
      <div className="message-bubble__indicator">
        <span className="message-bubble__dot" />
        <span className="message-bubble__sender">
          {message.role === 'user' ? 'You' : 'AI'}
        </span>
      </div>

      {message.title && message.role === 'bot' && (
        <h3 className="message-bubble__title">{message.title}</h3>
      )}

      {hasBlocks ? (
        <div className="message-bubble__blocks">
          {message.blocks!.map((block, index) => (
            <BlockRenderer key={index} block={block} />
          ))}
        </div>
      ) : (
        <ReactMarkdown
          remarkPlugins={[remarkMath]}
          rehypePlugins={[rehypeKatex]}
          components={{ p: ({ node, ...props }) => <p className="message-bubble__content" {...props} /> }}
        >
          {preprocessMath(message.content)}
        </ReactMarkdown>
      )}

      {/* Legacy support: render diagram/manim if present without blocks */}
      {!hasBlocks && message.diagramCode && (
        <MermaidDiagram code={message.diagramCode} />
      )}
      {!hasBlocks && message.manimCode && (
        <div className="message-bubble__manim">
          <ManimPlayer code={message.manimCode} />
          <details style={{ marginTop: '0.5rem' }}>
            <summary style={{ cursor: 'pointer', fontSize: '0.8rem', color: 'var(--text)' }}>
              View source code
            </summary>
            <CodeBlock code={message.manimCode} language="typescript" />
          </details>
        </div>
      )}

      <div className="message-bubble__meta">
        <span className="message-bubble__timestamp">
          {formatTimestamp(message.timestamp)}
        </span>
      </div>
    </div>
  );
}

export default MessageBubble;
