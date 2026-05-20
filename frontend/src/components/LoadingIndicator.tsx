/**
 * Visual loading indicator shown while waiting for an API response.
 * Uses animated dots with CSS animation and aria-live for accessibility.
 */
export function LoadingIndicator() {
  return (
    <div className="loading-indicator" aria-live="polite" role="status">
      <span className="loading-indicator__text">Thinking</span>
      <span className="loading-indicator__dots">
        <span className="loading-indicator__dot">.</span>
        <span className="loading-indicator__dot">.</span>
        <span className="loading-indicator__dot">.</span>
      </span>
    </div>
  );
}

export default LoadingIndicator;
