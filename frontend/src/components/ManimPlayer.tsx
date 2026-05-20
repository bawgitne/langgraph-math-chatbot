import { useRef, useEffect, useState } from 'react';

interface ManimPlayerProps {
  code: string;
}

const API_BASE = 'http://localhost:8000';
const MAX_RETRIES = 2;

/**
 * Renders manim-web animation. If code crashes, auto-sends to /api/fix-code
 * for LLM repair and retries (up to MAX_RETRIES times).
 */
export function ManimPlayer({ code }: ManimPlayerProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentCode, setCurrentCode] = useState(code);
  const [retryCount, setRetryCount] = useState(0);

  // Reset when new code arrives from parent
  useEffect(() => {
    setCurrentCode(code);
    setRetryCount(0);
    setError(null);
  }, [code]);

  useEffect(() => {
    if (!currentCode || !containerRef.current) return;

    let cancelled = false;

    const runAnimation = async () => {
      setIsPlaying(true);
      setError(null);

      try {
        const manim: any = await import('manim-web');
        const container = containerRef.current;
        if (!container || cancelled) return;

        container.innerHTML = '';

        let safeCode = currentCode
          .replace(/\bManim\./g, '')
          .replace(/\bmanim\./g, '')
          .replace(/new\s+manim\./g, 'new ')
          .replace(/(\w)'(\()/g, '$1\u2032$2');

        const scene = new manim.Scene(container, {
          width: 700, height: 400,
          backgroundColor: manim.BLACK, backgroundOpacity: 1,
        });

        const setupFn = new Function(
          'scene', 'manim',
          'Circle', 'Square', 'Triangle', 'Line', 'Arrow', 'Dot', 'Polygon', 'Arc',
          'Text', 'MathTex', 'Axes', 'NumberPlane', 'VGroup',
          'Create', 'FadeIn', 'FadeOut', 'Transform', 'Write', 'GrowFromCenter',
          'Indicate', 'DrawBorderThenFill', 'MoveAlongPath', 'Rotating',
          'RED', 'BLUE', 'GREEN', 'YELLOW', 'WHITE', 'PURPLE', 'ORANGE', 'PINK', 'BLACK',
          'UP', 'DOWN', 'LEFT', 'RIGHT', 'ORIGIN',
          'ValueTracker', 'ThreeDAxes', 'Surface3D', 'SurfacePresets', 'Dot3D', 'Line3D',
          `return (async () => { ${safeCode} })();`
        );

        await setupFn(
          scene, manim,
          manim.Circle, manim.Square, manim.Triangle, manim.Line, manim.Arrow, manim.Dot, manim.Polygon, manim.Arc,
          manim.Text, manim.MathTex, manim.Axes, manim.NumberPlane, manim.VGroup,
          manim.Create, manim.FadeIn, manim.FadeOut, manim.Transform, manim.Write, manim.GrowFromCenter,
          manim.Indicate, manim.DrawBorderThenFill, manim.MoveAlongPath, manim.Rotating,
          manim.RED, manim.BLUE, manim.GREEN, manim.YELLOW, manim.WHITE, manim.PURPLE, manim.ORANGE, manim.PINK, manim.BLACK,
          manim.UP, manim.DOWN, manim.LEFT, manim.RIGHT, manim.ORIGIN,
          manim.ValueTracker, manim.ThreeDAxes, manim.Surface3D, manim.SurfacePresets, manim.Dot3D, manim.Line3D,
        );

        if (!cancelled) setIsPlaying(false);
      } catch (err) {
        if (cancelled) return;
        const msg = err instanceof Error ? err.message : 'Animation failed';
        console.error(`[ManimPlayer] Error (attempt ${retryCount + 1}):`, msg);

        // Auto-fix: send code + error to backend
        if (retryCount < MAX_RETRIES) {
          try {
            const res = await fetch(`${API_BASE}/api/fix-code`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ code: currentCode, error: msg }),
            });
            const data = await res.json();
            if (data.code && data.code !== currentCode) {
              console.log(`[ManimPlayer] Got fixed code, retrying...`);
              setRetryCount(prev => prev + 1);
              setCurrentCode(data.code);
              return;
            }
          } catch { /* fix request failed */ }
        }

        setError(msg + (retryCount > 0 ? ` (after ${retryCount} fix attempts)` : ''));
        setIsPlaying(false);
      }
    };

    runAnimation();
    return () => { cancelled = true; };
  }, [currentCode, retryCount]);

  return (
    <div className="manim-player" style={{ margin: '1rem 0' }}>
      {error && (
        <div style={{
          color: '#fca5a5', fontSize: '0.8rem', padding: '0.5rem',
          background: 'rgba(239,68,68,0.1)', borderRadius: '6px', marginBottom: '0.5rem',
        }}>
          ⚠️ {error}
        </div>
      )}
      {isPlaying && (
        <div style={{ color: '#e0aaff', fontSize: '0.85rem', marginBottom: '0.5rem' }}>
          ▶ {retryCount > 0 ? `Fixing & retrying (${retryCount}/${MAX_RETRIES})...` : 'Playing animation...'}
        </div>
      )}
      <div
        ref={containerRef}
        style={{
          width: '100%', maxWidth: '700px', height: '400px',
          borderRadius: '8px', overflow: 'hidden', background: '#000',
        }}
      />
    </div>
  );
}

export default ManimPlayer;
