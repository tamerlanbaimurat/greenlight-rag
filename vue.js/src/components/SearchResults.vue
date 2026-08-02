<script setup>
import { computed } from 'vue'

const props = defineProps({
	results: {
		type: Array,
		default: () => [],
	},
	isLoading: {
		type: Boolean,
		default: false,
	},
})

const emit = defineEmits(['preview'])

const hasResults = computed(() => props.results.length > 0)

const getScoreColor = score => {
	if (score >= 0.8) return 'high'
	if (score >= 0.6) return 'medium'
	return 'low'
}

const getScoreLabel = score => {
	if (score >= 0.8) return 'High Match'
	if (score >= 0.6) return 'Good Match'
	return 'Fair Match'
}

const highlightText = text => {
	// Truncate very long texts
	if (text.length > 500) {
		return text.substring(0, 500) + '...'
	}
	return text
}

const formatMetadata = metadata => {
	if (!metadata || typeof metadata !== 'object') return []

	const entries = []
	const fileName =
		metadata.filename ||
		metadata.source_name ||
		metadata.file_path?.split('/').pop()
	if (fileName) {
		entries.push({ label: 'File', value: fileName })
	}
	if (metadata.chunk_index !== undefined) {
		entries.push({ label: 'Chunk', value: `#${metadata.chunk_index}` })
	}
	if (metadata.page_number) {
		entries.push({ label: 'Page', value: metadata.page_number })
	}

	return entries
}

const getPreviewDocument = result => {
	const metadata = result.metadata || {}
	const id = metadata.document_id || result.document_id
	if (!id) return null

	return {
		id,
		name: metadata.filename || metadata.source_name || metadata.file_path?.split('/').pop(),
		mediaType: metadata.media_type || metadata.content_type,
	}
}
</script>

<template>
	<div class="search-results">
		<!-- Loading State -->
		<div v-if="isLoading" class="loading-state">
			<div class="spinner-large"></div>
			<p class="loading-text">Searching through your documents...</p>
		</div>

		<!-- No Results -->
		<div v-else-if="!hasResults" class="empty-results">
			<svg
				class="empty-icon"
				viewBox="0 0 24 24"
				fill="none"
				stroke="currentColor"
			>
				<path
					stroke-linecap="round"
					stroke-linejoin="round"
					stroke-width="2"
					d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
				/>
			</svg>
			<h3 class="empty-title">No results yet</h3>
			<p class="empty-text">Enter a search query to find relevant documents</p>
		</div>

		<!-- Results List -->
		<div v-else class="results-list">
			<div class="results-header">
				<h3 class="results-title">
					<svg
						class="results-icon"
						viewBox="0 0 24 24"
						fill="none"
						stroke="currentColor"
					>
						<path
							stroke-linecap="round"
							stroke-linejoin="round"
							stroke-width="2"
							d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2"
						/>
					</svg>
					Found {{ results.length }} result{{ results.length > 1 ? 's' : '' }}
				</h3>
			</div>

			<transition-group name="list" tag="div" class="result-items">
				<div
					v-for="(result, index) in results"
					:key="result.id"
					class="result-item"
					:style="{ animationDelay: `${index * 0.05}s` }"
				>
					<!-- Result Header -->
					<div class="result-header">
						<div class="result-rank">
							<svg class="rank-icon" viewBox="0 0 24 24" fill="currentColor">
								<path
									d="M12 2L15.09 8.26L22 9.27L17 14.14L18.18 21.02L12 17.77L5.82 21.02L7 14.14L2 9.27L8.91 8.26L12 2Z"
								/>
							</svg>
							<span>{{ index + 1 }}</span>
						</div>
						<div class="result-score" :class="getScoreColor(result.score)">
							<svg
								class="score-icon"
								viewBox="0 0 24 24"
								fill="none"
								stroke="currentColor"
							>
								<path
									stroke-linecap="round"
									stroke-linejoin="round"
									stroke-width="2"
									d="M9 12l2 2 4-4M7.835 4.697a3.42 3.42 0 001.946-.806 3.42 3.42 0 014.438 0 3.42 3.42 0 001.946.806 3.42 3.42 0 013.138 3.138 3.42 3.42 0 00.806 1.946 3.42 3.42 0 010 4.438 3.42 3.42 0 00-.806 1.946 3.42 3.42 0 01-3.138 3.138 3.42 3.42 0 00-1.946.806 3.42 3.42 0 01-4.438 0 3.42 3.42 0 00-1.946-.806 3.42 3.42 0 01-3.138-3.138 3.42 3.42 0 00-.806-1.946 3.42 3.42 0 010-4.438 3.42 3.42 0 00.806-1.946 3.42 3.42 0 013.138-3.138z"
								/>
							</svg>
							<span class="score-label">{{ getScoreLabel(result.score) }}</span>
							<span class="score-value"
								>{{ (result.score * 100).toFixed(0) }}%</span
							>
						</div>
					</div>

					<!-- Result Content -->
					<div class="result-content">
						<p class="result-text">{{ highlightText(result.text) }}</p>
					</div>
					<button
						v-if="getPreviewDocument(result)"
						class="preview-button"
						type="button"
						@click="emit('preview', getPreviewDocument(result))"
					>
						Preview document
					</button>

					<!-- Result Metadata -->
					<div
						v-if="formatMetadata(result.metadata).length > 0"
						class="result-metadata"
					>
						<div
							v-for="meta in formatMetadata(result.metadata)"
							:key="meta.label"
							class="metadata-item"
						>
							<span class="metadata-label">{{ meta.label }}:</span>
							<span class="metadata-value">{{ meta.value }}</span>
						</div>
					</div>
				</div>
			</transition-group>
		</div>
	</div>
</template>

<style scoped>
.search-results {
	width: 100%;
	min-height: 300px;
}

.loading-state {
	display: flex;
	flex-direction: column;
	align-items: center;
	justify-content: center;
	padding: 4rem 2rem;
}

.spinner-large {
	width: 64px;
	height: 64px;
	border: 4px solid var(--border-color);
	border-top-color: var(--primary-green);
	border-radius: 50%;
	animation: spin 0.8s linear infinite;
	margin-bottom: 1.5rem;
}

.loading-text {
	font-size: 1rem;
	color: var(--text-secondary);
	text-align: center;
}

.empty-results {
	display: flex;
	flex-direction: column;
	align-items: center;
	justify-content: center;
	padding: 4rem 2rem;
	text-align: center;
}

.empty-icon {
	width: 64px;
	height: 64px;
	color: var(--text-muted);
	margin-bottom: 1.5rem;
	opacity: 0.5;
}

.empty-title {
	font-size: 1.5rem;
	font-weight: 600;
	color: var(--text-primary);
	margin-bottom: 0.5rem;
}

.empty-text {
	font-size: 1rem;
	color: var(--text-muted);
}

.results-list {
	animation: fadeIn 0.5s ease-out;
}

.results-header {
	margin-bottom: 1.5rem;
}

.results-title {
	display: flex;
	align-items: center;
	gap: 0.75rem;
	font-size: 1.25rem;
	font-weight: 600;
	color: var(--text-primary);
	margin: 0;
}

.results-icon {
	width: 24px;
	height: 24px;
	color: var(--primary-green);
}

.result-items {
	display: flex;
	flex-direction: column;
	gap: 1rem;
}

.result-item {
	padding: 1.5rem;
	background: var(--bg-secondary);
	border: 1px solid var(--border-color);
	border-radius: 12px;
	transition: all 0.3s ease;
	animation: slideUp 0.5s ease-out backwards;
}

.result-item:hover {
	border-color: var(--primary-green);
	transform: translateX(4px);
	box-shadow: 0 4px 20px rgba(16, 185, 129, 0.15);
}

.result-header {
	display: flex;
	align-items: center;
	justify-content: space-between;
	margin-bottom: 1rem;
	padding-bottom: 1rem;
	border-bottom: 1px solid var(--border-color);
}

.result-rank {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	font-size: 1.125rem;
	font-weight: 700;
	color: var(--text-primary);
}

.rank-icon {
	width: 20px;
	height: 20px;
	color: var(--primary-green);
}

.result-score {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	padding: 0.5rem 1rem;
	border-radius: 20px;
	font-size: 0.875rem;
	font-weight: 600;
}

.result-score.high {
	background: rgba(16, 185, 129, 0.15);
	color: var(--success);
	border: 1px solid rgba(16, 185, 129, 0.3);
}

.result-score.medium {
	background: rgba(245, 158, 11, 0.15);
	color: var(--warning);
	border: 1px solid rgba(245, 158, 11, 0.3);
}

.result-score.low {
	background: rgba(148, 163, 184, 0.15);
	color: var(--text-muted);
	border: 1px solid rgba(148, 163, 184, 0.3);
}

.score-icon {
	width: 16px;
	height: 16px;
}

.score-label {
	font-weight: 500;
}

.score-value {
	font-weight: 700;
}

.result-content {
	margin-bottom: 1rem;
}

.preview-button {
	margin: 0 0 1rem;
	padding: 0.5rem 0.9rem;
	border: 1px solid var(--primary-green);
	border-radius: 8px;
	background: transparent;
	color: var(--primary-green);
	font: inherit;
	font-size: 0.875rem;
	font-weight: 600;
	cursor: pointer;
}

.preview-button:hover,
.preview-button:focus-visible {
	background: rgba(16, 185, 129, 0.12);
	color: var(--primary-light);
}

.result-text {
	font-size: 1rem;
	line-height: 1.7;
	color: var(--text-secondary);
	margin: 0;
}

.result-metadata {
	display: flex;
	flex-wrap: wrap;
	gap: 1rem;
	padding-top: 1rem;
	border-top: 1px solid var(--border-color);
}

.metadata-item {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	padding: 0.5rem 0.75rem;
	background: var(--bg-primary);
	border-radius: 6px;
	font-size: 0.875rem;
}

.metadata-label {
	color: var(--text-muted);
	font-weight: 500;
}

.metadata-value {
	color: var(--primary-green);
	font-weight: 600;
}

.list-enter-active {
	transition: all 0.5s ease;
}

.list-leave-active {
	transition: all 0.3s ease;
}

.list-enter-from {
	opacity: 0;
	transform: translateY(20px);
}

.list-leave-to {
	opacity: 0;
	transform: translateX(-20px);
}

@media (max-width: 768px) {
	.result-header {
		flex-direction: column;
		gap: 0.75rem;
		align-items: flex-start;
	}

	.result-score {
		width: 100%;
		justify-content: center;
	}

	.result-metadata {
		flex-direction: column;
		gap: 0.5rem;
	}

	.metadata-item {
		justify-content: space-between;
	}
}
</style>
