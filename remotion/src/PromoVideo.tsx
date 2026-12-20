import React from 'react';
import {
  AbsoluteFill,
  Audio,
  Img,
  Sequence,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';

export type Feature = {
  title: string;
  detail: string;
};

export type Palette = {
  bg_top: string;
  bg_bottom: string;
  ink: string;
  muted: string;
  accent: string;
  accent_2: string;
  card: string;
  tag_bg: string;
  tag_fg: string;
  cta_bg: string;
  cta_fg: string;
};

export type PromoProps = {
  brand_name: string;
  product_name: string;
  product_image: string;
  headline: string;
  subheadline: string;
  pain_headline: string;
  pain_detail: string;
  features: Feature[];
  cta_headline: string;
  cta_detail: string;
  cta_label: string;
  legal_note: string;
  palette: Palette;
  audio?: string;
};

const FONT =
  '"Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Segoe UI", Arial, sans-serif';
const CLAMP = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'} as const;

const PAIN_FRAMES = 90;
const REVEAL_FRAMES = 90;
const FEATURE_FRAMES = 180;
const CTA_FRAMES = 180;
const TOTAL_FRAMES = PAIN_FRAMES + REVEAL_FRAMES + FEATURE_FRAMES * 3 + CTA_FRAMES;

const sceneOpacity = (frame: number, duration: number, fadeIn = 14, fadeOut = 16) =>
  interpolate(
    frame,
    [0, fadeIn, Math.max(fadeIn + 1, duration - fadeOut), duration],
    [0, 1, 1, 0],
    CLAMP
  );

const enterSpring = (frame: number, fps: number, delay = 0, duration = 24) =>
  spring({
    frame: Math.max(0, frame - delay),
    fps,
    config: {damping: 200},
    durationInFrames: duration,
  });

const fitSize = (text: string, base: number, min: number, comfortable: number, step = 2.4) =>
  Math.max(min, base - Math.max(0, Array.from(text).length - comfortable) * step);

const numberLabel = (n: number) => String(n).padStart(2, '0');

const ProductCard: React.FC<{
  src: string;
  palette: Palette;
  width: number;
  height: number;
  style?: React.CSSProperties;
  rotate?: number;
}> = ({src, palette, width, height, style, rotate = 0}) => {
  return (
    <div
      style={{
        width,
        height,
        padding: 26,
        borderRadius: 44,
        background: palette.card,
        boxShadow: '0 42px 100px rgba(0, 0, 0, 0.22)',
        border: `1px solid rgba(255,255,255,0.5)`,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        transform: `rotate(${rotate}deg)`,
        overflow: 'hidden',
        ...style,
      }}
    >
      <Img
        src={src}
        style={{
          maxWidth: '100%',
          maxHeight: '100%',
          objectFit: 'contain',
          display: 'block',
        }}
      />
    </div>
  );
};

const AmbientBackground: React.FC<{palette: Palette}> = ({palette}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const drift = interpolate(frame, [0, durationInFrames], [0, 1], CLAMP);
  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(145deg, ${palette.bg_top} 0%, ${palette.bg_bottom} 100%)`,
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          position: 'absolute',
          width: 760,
          height: 760,
          borderRadius: '50%',
          left: 500 + drift * 36,
          top: -190,
          background: `radial-gradient(circle at 40% 40%, ${palette.accent} 0%, rgba(201,240,107,0) 68%)`,
          opacity: 0.7,
        }}
      />
      <div
        style={{
          position: 'absolute',
          width: 520,
          height: 520,
          borderRadius: '50%',
          left: -220,
          bottom: -100 + drift * 26,
          background: `radial-gradient(circle at 50% 50%, ${palette.accent_2} 0%, rgba(255,122,92,0) 70%)`,
          opacity: 0.45,
        }}
      />
      <div
        style={{
          position: 'absolute',
          inset: 0,
          backgroundImage:
            'linear-gradient(rgba(16,32,28,0.035) 1px, transparent 1px), linear-gradient(90deg, rgba(16,32,28,0.035) 1px, transparent 1px)',
          backgroundSize: '72px 72px',
          maskImage: 'linear-gradient(to bottom, transparent, black 15%, black 85%, transparent)',
        }}
      />
    </AbsoluteFill>
  );
};

const TopBar: React.FC<{props: PromoProps}> = ({props}) => {
  const brand = props.brand_name || props.product_name || 'PRODUCT';
  return (
    <div
      style={{
        position: 'absolute',
        top: 58,
        left: 64,
        right: 64,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        zIndex: 20,
        fontFamily: FONT,
      }}
    >
      <div
        style={{
          padding: '13px 24px',
          borderRadius: 999,
          background: props.palette.tag_bg,
          color: props.palette.tag_fg,
          fontSize: 24,
          fontWeight: 700,
          letterSpacing: 1,
          maxWidth: 640,
          overflow: 'hidden',
          textOverflow: 'ellipsis',
          whiteSpace: 'nowrap',
        }}
      >
        {brand}
      </div>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 10,
          color: props.palette.muted,
          fontSize: 21,
          fontWeight: 600,
        }}
      >
        <span
          style={{
            width: 12,
            height: 12,
            borderRadius: '50%',
            background: props.palette.accent_2,
            display: 'inline-block',
          }}
        />
        30s
      </div>
    </div>
  );
};

const ProgressBar: React.FC<{palette: Palette}> = ({palette}) => {
  const frame = useCurrentFrame();
  const {durationInFrames} = useVideoConfig();
  const progress = Math.max(0, Math.min(1, frame / (durationInFrames - 1)));
  return (
    <div
      style={{
        position: 'absolute',
        left: 64,
        right: 64,
        bottom: 50,
        height: 6,
        borderRadius: 999,
        background: 'rgba(16,32,28,0.12)',
        overflow: 'hidden',
        zIndex: 20,
      }}
    >
      <div
        style={{
          width: `${progress * 100}%`,
          height: '100%',
          background: palette.accent_2,
          borderRadius: 999,
        }}
      />
    </div>
  );
};

const SceneNumber: React.FC<{n: number; palette: Palette}> = ({n, palette}) => {
  return (
    <div
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: 14,
        fontFamily: FONT,
        color: palette.muted,
        fontSize: 24,
        fontWeight: 700,
        letterSpacing: 2,
      }}
    >
      <span
        style={{
          width: 54,
          height: 54,
          borderRadius: '50%',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          background: palette.accent,
          color: palette.ink,
          fontSize: 22,
          letterSpacing: 0,
        }}
      >
        {numberLabel(n)}
      </span>
      <span style={{width: 80, height: 2, background: palette.muted, opacity: 0.35}} />
    </div>
  );
};

const PainScene: React.FC<{props: PromoProps}> = ({props}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const opacity = sceneOpacity(frame, PAIN_FRAMES, 10, 14);
  const enter = enterSpring(frame, fps, 2, 26);
  const drift = interpolate(frame, [0, PAIN_FRAMES], [0, -20], CLAMP);
  const headline = props.pain_headline || 'A problem worth solving';
  const detail = props.pain_detail || '';
  return (
    <AbsoluteFill style={{opacity, fontFamily: FONT, color: props.palette.ink}}>
      <div
        style={{
          position: 'absolute',
          left: 64,
          right: 64,
          top: 176,
          display: 'flex',
          flexDirection: 'column',
          gap: 22,
        }}
      >
        <SceneNumber n={1} palette={props.palette} />
        <div
          style={{
            fontSize: fitSize(headline, 84, 56, 10, 2.6),
            fontWeight: 800,
            lineHeight: 1.17,
            letterSpacing: -1.5,
            maxWidth: 930,
            transform: `translateY(${interpolate(enter, [0, 1], [46, 0])}px)`,
          }}
        >
          “{headline}”
        </div>
        {detail ? (
          <div
            style={{
              fontSize: fitSize(detail, 36, 28, 44, 1.2),
              lineHeight: 1.55,
              color: props.palette.muted,
              maxWidth: 800,
              opacity: interpolate(enter, [0, 1], [0, 1]),
              transform: `translateY(${interpolate(enter, [0, 1], [26, 0])}px)`,
            }}
          >
            {detail}
          </div>
        ) : null}
      </div>
      <div
        style={{
          position: 'absolute',
          right: -180 + drift,
          bottom: -220,
          width: 680,
          height: 680,
          borderRadius: '50%',
          background: props.palette.accent_2,
          opacity: 0.22,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: 64,
          bottom: 128,
          fontSize: 24,
          color: props.palette.muted,
          opacity: 0.85,
        }}
      >
        {props.product_name}
      </div>
    </AbsoluteFill>
  );
};

const RevealScene: React.FC<{props: PromoProps}> = ({props}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const opacity = sceneOpacity(frame, REVEAL_FRAMES, 12, 10);
  const enter = enterSpring(frame, fps, 2, 28);
  const float = Math.sin(frame / 26) * 8;
  return (
    <AbsoluteFill style={{opacity, fontFamily: FONT, color: props.palette.ink}}>
      <div style={{position: 'absolute', left: 64, right: 64, top: 166}}>
        <SceneNumber n={2} palette={props.palette} />
        <div
          style={{
            marginTop: 20,
            fontSize: fitSize(props.headline || props.product_name, 84, 54, 18),
            fontWeight: 800,
            lineHeight: 1.17,
            letterSpacing: -1.2,
            transform: `translateY(${interpolate(enter, [0, 1], [36, 0])}px)`,
          }}
        >
          {props.headline || props.product_name}
        </div>
        {props.subheadline ? (
          <div
            style={{
              marginTop: 14,
              fontSize: fitSize(props.subheadline, 34, 26, 44, 1.1),
              lineHeight: 1.45,
              color: props.palette.muted,
              maxWidth: 860,
              opacity: interpolate(enter, [0, 1], [0, 1]),
            }}
          >
            {props.subheadline}
          </div>
        ) : null}
      </div>
      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: 910 + float,
          width: 720,
          height: 720,
          marginLeft: -360,
          marginTop: -360,
          borderRadius: '50%',
          background: props.palette.accent,
          opacity: 0.9,
          transform: `scale(${interpolate(enter, [0, 1], [0.86, 1])})`,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: 840 + float,
          transform: `translateX(-50%) scale(${interpolate(enter, [0, 1], [0.9, 1])})`,
        }}
      >
        <ProductCard
          src={props.product_image}
          palette={props.palette}
          width={560}
          height={560}
          style={{background: props.palette.card}}
        />
      </div>
    </AbsoluteFill>
  );
};

const FeatureScene: React.FC<{props: PromoProps; feature: Feature; index: number}> = ({
  props,
  feature,
  index,
}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const opacity = sceneOpacity(frame, FEATURE_FRAMES, 12, 12);
  const enter = enterSpring(frame, fps, 2, 24);
  const float = Math.sin((frame + index * 30) / 26) * 6;
  const title = feature.title || props.headline || props.product_name;
  const detail = feature.detail || props.subheadline || '';
  const flip = index % 2 === 1;
  return (
    <AbsoluteFill style={{opacity, fontFamily: FONT, color: props.palette.ink}}>
      <div
        style={{
          position: 'absolute',
          left: 64,
          right: 64,
          top: 166,
        }}
      >
        <SceneNumber n={3} palette={props.palette} />
        <div
          style={{
            marginTop: 22,
            display: 'flex',
            alignItems: 'flex-start',
            gap: 26,
          }}
        >
          <div
            style={{
              fontSize: 150,
              fontWeight: 800,
              lineHeight: 0.85,
              color: props.palette.accent_2,
              opacity: 0.9,
              letterSpacing: -6,
              transform: `translateY(${interpolate(enter, [0, 1], [28, 0])}px)`,
            }}
          >
            {numberLabel(index + 1)}
          </div>
          <div style={{paddingTop: 8, flex: 1}}>
            <div
              style={{
                fontSize: fitSize(title, 66, 46, 18, 1.8),
                fontWeight: 800,
                lineHeight: 1.2,
                letterSpacing: -0.8,
                transform: `translateY(${interpolate(enter, [0, 1], [32, 0])}px)`,
              }}
            >
              {title}
            </div>
            {detail ? (
              <div
                style={{
                  marginTop: 16,
                  fontSize: fitSize(detail, 34, 26, 42, 1.1),
                  lineHeight: 1.5,
                  color: props.palette.muted,
                  maxWidth: 760,
                  opacity: interpolate(enter, [0, 1], [0, 1]),
                }}
              >
                {detail}
              </div>
            ) : null}
          </div>
        </div>
      </div>
      <div
        style={{
          position: 'absolute',
          left: flip ? 420 : -160,
          top: 940 + float,
          width: 640,
          height: 640,
          borderRadius: '50%',
          background: index % 2 === 0 ? props.palette.accent : props.palette.accent_2,
          opacity: index % 2 === 0 ? 0.92 : 0.72,
        }}
      />
      <div
        style={{
          position: 'absolute',
          left: '50%',
          top: 880 + float,
          transform: `translateX(-50%) scale(${interpolate(enter, [0, 1], [0.9, 1])})`,
        }}
      >
        <ProductCard
          src={props.product_image}
          palette={props.palette}
          width={500}
          height={500}
        />
      </div>
    </AbsoluteFill>
  );
};

const CtaScene: React.FC<{props: PromoProps}> = ({props}) => {
  const frame = useCurrentFrame();
  const {fps} = useVideoConfig();
  const opacity = sceneOpacity(frame, CTA_FRAMES, 12, 1);
  const enter = enterSpring(frame, fps, 2, 26);
  const float = Math.sin(frame / 26) * 7;
  const headline = props.cta_headline || props.headline || 'Learn more';
  const detail = props.cta_detail || '';
  return (
    <AbsoluteFill style={{opacity, fontFamily: FONT, color: props.palette.ink}}>
      <div
        style={{
          position: 'absolute',
          left: 64,
          right: 64,
          top: 170,
        }}
      >
        <SceneNumber n={4} palette={props.palette} />
        <div
          style={{
            marginTop: 22,
            fontSize: fitSize(headline, 94, 58, 17, 2.2),
            fontWeight: 800,
            lineHeight: 1.16,
            letterSpacing: -1.6,
            maxWidth: 920,
            transform: `translateY(${interpolate(enter, [0, 1], [42, 0])}px)`,
          }}
        >
          {headline}
        </div>
        {detail ? (
          <div
            style={{
              marginTop: 18,
              fontSize: fitSize(detail, 36, 27, 44, 1.2),
              lineHeight: 1.5,
              color: props.palette.muted,
              maxWidth: 820,
              opacity: interpolate(enter, [0, 1], [0, 1]),
            }}
          >
            {detail}
          </div>
        ) : null}
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 16,
            marginTop: 34,
            padding: '24px 40px',
            borderRadius: 999,
            background: props.palette.cta_bg,
            color: props.palette.cta_fg,
            fontSize: 32,
            fontWeight: 800,
            boxShadow: '0 22px 50px rgba(0,0,0,0.2)',
            transform: `scale(${interpolate(enter, [0, 1], [0.88, 1])})`,
          }}
        >
          {props.cta_label || props.headline || props.product_name}
          <span style={{fontSize: 34, lineHeight: 1}}>→</span>
        </div>
        {props.legal_note ? (
          <div
            style={{
              marginTop: 28,
              fontSize: fitSize(props.legal_note, 23, 17, 60, 0.5),
              lineHeight: 1.45,
              color: props.palette.muted,
              maxWidth: 860,
              opacity: 0.9,
            }}
          >
            {props.legal_note}
          </div>
        ) : null}
      </div>
      <div
        style={{
          position: 'absolute',
          right: -120,
          bottom: -140 + float,
          width: 640,
          height: 640,
          borderRadius: '50%',
          background: props.palette.accent,
          opacity: 0.86,
        }}
      />
      <div
        style={{
          position: 'absolute',
          right: 60,
          bottom: 120 + float,
          transform: `rotate(${interpolate(enter, [0, 1], [5, -3])}deg)`,
        }}
      >
        <ProductCard
          src={props.product_image}
          palette={props.palette}
          width={360}
          height={360}
        />
      </div>
    </AbsoluteFill>
  );
};

export const PromoVideo: React.FC<PromoProps> = (props) => {
  const features = Array.from({length: 3}, (_, index) => {
    const item = props.features?.[index];
    return {title: item?.title || '', detail: item?.detail || ''};
  });
  return (
    <AbsoluteFill style={{fontFamily: FONT}}>
      <AmbientBackground palette={props.palette} />
      <Sequence from={0} durationInFrames={PAIN_FRAMES}>
        <PainScene props={props} />
      </Sequence>
      <Sequence from={PAIN_FRAMES} durationInFrames={REVEAL_FRAMES}>
        <RevealScene props={props} />
      </Sequence>
      {features.map((feature, index) => (
        <Sequence
          key={index}
          from={PAIN_FRAMES + REVEAL_FRAMES + index * FEATURE_FRAMES}
          durationInFrames={FEATURE_FRAMES}
        >
          <FeatureScene props={props} feature={feature} index={index} />
        </Sequence>
      ))}
      <Sequence from={TOTAL_FRAMES - CTA_FRAMES} durationInFrames={CTA_FRAMES}>
        <CtaScene props={props} />
      </Sequence>
      <TopBar props={props} />
      <ProgressBar palette={props.palette} />
      {props.audio ? <Audio src={props.audio} volume={0.75} /> : null}
    </AbsoluteFill>
  );
};
