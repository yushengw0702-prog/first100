import React from 'react';
import {Composition} from 'remotion';
import {PromoVideo, type PromoProps} from './PromoVideo';
import {defaultProps} from './defaults';

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="PromoVideo"
      component={PromoVideo}
      durationInFrames={900}
      fps={30}
      width={1080}
      height={1440}
      defaultProps={defaultProps as PromoProps}
    />
  );
};
