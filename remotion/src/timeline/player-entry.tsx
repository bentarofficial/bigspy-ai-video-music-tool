// Gói thành server/static/editor/player.js (esbuild) để trang Editor (JS thuần) nhúng Remotion Player.
import React, {useEffect, useImperativeHandle, useRef, useState, forwardRef} from 'react';
import {prefetch} from 'remotion';
import {createRoot} from 'react-dom/client';
import {Player, type PlayerRef} from '@remotion/player';
import {Timeline, mediaUrl} from './Timeline';
import {FILTER_CATEGORIES, FILTER_PRESETS, gradeStyle} from '../colorFilter';
import {timelineDuration, type TimelineProps} from './types';

type Api = {
	update: (p: TimelineProps) => void;
	player: () => PlayerRef | null;
};

// Phát trong Studio dùng thẻ <video> đọc file qua mạng: clip kế tiếp chỉ bắt đầu tải khi tới lượt
// -> Player đứng chờ (giật) ngay chỗ chuyển cảnh. Nạp sẵn vào bộ nhớ (blob) các clip sắp phát.
const AHEAD = 12; // giây
const usePrefetchAhead = (pref: React.RefObject<PlayerRef | null>, props: TimelineProps) => {
	const loaded = useRef(new Map<string, () => void>());
	useEffect(() => {
		const p = pref.current;
		if (!p) return;
		const want = (frame: number) => {
			const t = frame / props.fps;
			for (const c of props.clips) {
				// chỉ clip kho (clips/, đã chuẩn hoá ~10–20MB); file nhạc / video tự nhập có thể hàng trăm MB–GB
				// -> nạp cả file vào RAM sẽ treo trình duyệt, để trình duyệt tự đọc dần
				if (c.type !== 'video' || !c.src?.startsWith('clips/')) continue;
				if (c.start + c.dur < t - 1 || c.start > t + AHEAD) continue;
				const url = mediaUrl(c.src);
				if (!loaded.current.has(url)) loaded.current.set(url, prefetch(url, {method: 'blob-url'}).free);
			}
		};
		// giải phóng clip không còn trong timeline
		const srcs = new Set(props.clips.filter((c) => c.src).map((c) => mediaUrl(c.src!)));
		for (const [url, free] of loaded.current) if (!srcs.has(url)) { free(); loaded.current.delete(url); }
		want(p.getCurrentFrame());
		const onFrame = (e: {detail: {frame: number}}) => want(e.detail.frame);
		const onSeek = (e: {detail: {frame: number}}) => want(e.detail.frame);
		p.addEventListener('frameupdate', onFrame);
		p.addEventListener('seeked', onSeek);
		return () => {
			p.removeEventListener('frameupdate', onFrame);
			p.removeEventListener('seeked', onSeek);
		};
	}, [pref, props]);
};

const Host = forwardRef<Api, {initial: TimelineProps}>(({initial}, ref) => {
	const [props, setProps] = useState(initial);
	const pref = useRef<PlayerRef>(null);
	useImperativeHandle(ref, () => ({update: (p) => setProps(p), player: () => pref.current}), []);
	usePrefetchAhead(pref, props);
	return (
		<Player
			ref={pref}
			component={Timeline}
			inputProps={props}
			fps={props.fps}
			compositionWidth={props.width}
			compositionHeight={props.height}
			durationInFrames={Math.max(1, Math.ceil(timelineDuration(props) * props.fps))}
			style={{width: '100%', height: '100%'}}
			acknowledgeRemotionLicense
			numberOfSharedAudioTags={8}
		/>
	);
});

// eslint-disable-next-line @typescript-eslint/no-explicit-any
(window as any).TLPlayer = {
	FILTER_PRESETS,
	FILTER_CATEGORIES,
	gradeStyle,
	mount(el: HTMLElement, initial: TimelineProps): Promise<Api> {
		return new Promise((resolve) => {
			const root = createRoot(el);
			root.render(
				<Host
					initial={initial}
					ref={(api) => {
						if (api) resolve(api);
					}}
				/>,
			);
		});
	},
};
