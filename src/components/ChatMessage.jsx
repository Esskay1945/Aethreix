import React from 'react';
import EvidenceCard from './EvidenceCard.jsx';

export default function ChatMessage({ message }) {
  const isUser = message.role === 'user';

  // Simple markdown-like rendering (bold, code)
  const renderText = (text) => {
    if (!text) return null;

    return text.split('\n').map((line, i) => (
      <React.Fragment key={i}>
        {i > 0 && <br />}
        {line.replace(/^- /, '• ').split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, j) => {
          if (part.startsWith('**') && part.endsWith('**')) return <strong key={j}>{part.slice(2, -2)}</strong>;
          if (part.startsWith('`') && part.endsWith('`')) return <code key={j}>{part.slice(1, -1)}</code>;
          return part;
        })}
      </React.Fragment>
    ));
  };

  return (
    <div className={`message ${isUser ? 'user' : 'ai'}`}>
      <div className="message-avatar">
        {isUser ? 'U' : 'A'}
      </div>
      <div>
        <div className="message-bubble">
          {renderText(message.text)}
          {message.isStreaming && <span className="streaming-cursor">▌</span>}
        </div>
        {message.evidence && <EvidenceCard evidence={message.evidence} />}
      </div>
    </div>
  );
}
