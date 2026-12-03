import React from 'react';
import {AbsoluteFill, Sequence, useCurrentFrame} from 'remotion';
import {TextClip} from './TextClip';
import type {Clip} from './types';
import '../fonts';

export type TextSheetProps = {width: number; height: number; clips: Clip[]};

/** Xuất nhanh bằng FFmpeg: khung thứ i = khối chữ thứ i đứng yên (nền trong suốt) -> ảnh PNG để FFmpeg đè lên video.
 *  Chữ vẫn do Remotion vẽ nên giống hệt bản xem trước (phông, viền, bóng, nền hộp). */
export const TextSheet: React.FC<TextSheetProps> = ({clips}) => {
	const f = useCurrentFrame();
	const c = clips[f];
	if (!c?.title) return null;
	const still: Clip = {...c, title: {...c.title, animIn: 'none', animOut: 'none', animation: 'none'}};
	return (
		<AbsoluteFill>
			{/* lùi 100 khung: dòng phụ đã hiện hẳn, chưa tới lúc ẩn */}
			<Sequence from={f - 100} durationInFrames={100000} layout="none">
				<TextClip c={still} frames={100000} />
			</Sequence>
		</AbsoluteFill>
	);
};
