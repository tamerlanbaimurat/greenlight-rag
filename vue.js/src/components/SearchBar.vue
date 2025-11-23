<script setup>
import axios from 'axios'
import { ref } from 'vue'

const emit = defineEmits(['search-results', 'search-start', 'search-end'])

const query = ref('')
const limit = ref(10)
const threshold = ref(0.5)
const showAdvanced = ref(false)

const search = async () => {
	if (!query.value.trim()) return

	emit('search-start')

	try {
		const response = await axios.post('/api/search', {
			query: query.value,
			limit: limit.value,
			score_threshold: threshold.value,
		})

		emit('search-results', response.data.results || [])
	} catch (error) {
		console.error('Search failed:', error)
		emit('search-results', [])
	} finally {
		emit('search-end')
	}
}

const handleKeyPress = e => {
	if (e.key === 'Enter') {
		search()
	}
}

const toggleAdvanced = () => {
	showAdvanced.value = !showAdvanced.value
}
</script>

<template>
	<div class="search-bar">
		<div class="search-input-wrapper">
			<svg
				class="search-icon"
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
			<input
				v-model="query"
				type="text"
				class="search-input"
				placeholder="Search your documents... (e.g., 'machine learning algorithms')"
				@keypress="handleKeyPress"
			/>
			<button class="btn-search" @click="search">
				<svg viewBox="0 0 24 24" fill="none" stroke="currentColor">
					<path
						stroke-linecap="round"
						stroke-linejoin="round"
						stroke-width="2"
						d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
					/>
				</svg>
				Search
			</button>
		</div>

		<!-- Advanced Options Toggle -->
		<button class="btn-advanced" @click="toggleAdvanced">
			<svg
				class="advanced-icon"
				viewBox="0 0 24 24"
				fill="none"
				stroke="currentColor"
			>
				<path
					stroke-linecap="round"
					stroke-linejoin="round"
					stroke-width="2"
					d="M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4"
				/>
			</svg>
			Advanced Options
			<svg
				class="chevron"
				:class="{ open: showAdvanced }"
				viewBox="0 0 24 24"
				fill="none"
				stroke="currentColor"
			>
				<path
					stroke-linecap="round"
					stroke-linejoin="round"
					stroke-width="2"
					d="M19 9l-7 7-7-7"
				/>
			</svg>
		</button>

		<!-- Advanced Options Panel -->
		<transition name="slide-down">
			<div v-show="showAdvanced" class="advanced-options">
				<div class="option-group">
					<label class="option-label">
						<svg
							class="label-icon"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
						>
							<path
								stroke-linecap="round"
								stroke-linejoin="round"
								stroke-width="2"
								d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"
							/>
						</svg>
						Maximum Results
						<span class="option-value">{{ limit }}</span>
					</label>
					<input
						v-model.number="limit"
						type="range"
						min="1"
						max="50"
						class="slider"
					/>
					<div class="range-labels">
						<span>1</span>
						<span>50</span>
					</div>
				</div>

				<div class="option-group">
					<label class="option-label">
						<svg
							class="label-icon"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
						>
							<path
								stroke-linecap="round"
								stroke-linejoin="round"
								stroke-width="2"
								d="M13 10V3L4 14h7v7l9-11h-7z"
							/>
						</svg>
						Similarity Threshold
						<span class="option-value">{{ threshold.toFixed(2) }}</span>
					</label>
					<input
						v-model.number="threshold"
						type="range"
						min="0"
						max="1"
						step="0.05"
						class="slider"
					/>
					<div class="range-labels">
						<span>0.0 (Less strict)</span>
						<span>1.0 (Very strict)</span>
					</div>
				</div>

				<div class="option-info">
					<svg
						class="info-icon"
						viewBox="0 0 24 24"
						fill="none"
						stroke="currentColor"
					>
						<path
							stroke-linecap="round"
							stroke-linejoin="round"
							stroke-width="2"
							d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
						/>
					</svg>
					<p class="info-text">
						Higher threshold values return more relevant results but may return
						fewer results overall.
					</p>
				</div>
			</div>
		</transition>
	</div>
</template>

<style scoped>
.search-bar {
	width: 100%;
	margin-bottom: 2rem;
}

.search-input-wrapper {
	display: flex;
	align-items: center;
	gap: 1rem;
	padding: 1rem 1.5rem;
	background: var(--bg-secondary);
	border: 2px solid var(--border-color);
	border-radius: 12px;
	transition: all 0.3s ease;
}

.search-input-wrapper:focus-within {
	border-color: var(--primary-green);
	box-shadow: 0 0 0 4px rgba(16, 185, 129, 0.1);
}

.search-icon {
	width: 24px;
	height: 24px;
	color: var(--text-muted);
	flex-shrink: 0;
}

.search-input {
	flex: 1;
	background: transparent;
	border: none;
	outline: none;
	font-size: 1rem;
	color: var(--text-primary);
	font-family: inherit;
}

.search-input::placeholder {
	color: var(--text-muted);
}

.btn-search {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	padding: 0.75rem 1.5rem;
	background: var(--primary-green);
	color: white;
	border: none;
	border-radius: 8px;
	font-size: 1rem;
	font-weight: 600;
	cursor: pointer;
	transition: all 0.3s ease;
	flex-shrink: 0;
}

.btn-search:hover {
	background: var(--primary-dark);
	transform: translateY(-2px);
	box-shadow: 0 4px 12px rgba(16, 185, 129, 0.3);
}

.btn-search svg {
	width: 20px;
	height: 20px;
}

.btn-advanced {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	margin-top: 1rem;
	padding: 0.75rem 1rem;
	background: transparent;
	border: 1px solid var(--border-color);
	border-radius: 8px;
	color: var(--text-secondary);
	font-size: 0.875rem;
	font-weight: 500;
	cursor: pointer;
	transition: all 0.3s ease;
}

.btn-advanced:hover {
	border-color: var(--primary-green);
	color: var(--primary-green);
	background: rgba(16, 185, 129, 0.05);
}

.advanced-icon {
	width: 18px;
	height: 18px;
}

.chevron {
	width: 16px;
	height: 16px;
	margin-left: auto;
	transition: transform 0.3s ease;
}

.chevron.open {
	transform: rotate(180deg);
}

.advanced-options {
	margin-top: 1rem;
	padding: 1.5rem;
	background: var(--bg-secondary);
	border: 1px solid var(--border-color);
	border-radius: 12px;
}

.option-group {
	margin-bottom: 1.5rem;
}

.option-group:last-of-type {
	margin-bottom: 1rem;
}

.option-label {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	font-size: 0.875rem;
	font-weight: 600;
	color: var(--text-primary);
	margin-bottom: 0.75rem;
}

.label-icon {
	width: 18px;
	height: 18px;
	color: var(--primary-green);
}

.option-value {
	margin-left: auto;
	padding: 0.25rem 0.75rem;
	background: rgba(16, 185, 129, 0.1);
	border-radius: 12px;
	color: var(--primary-green);
	font-weight: 700;
}

.slider {
	width: 100%;
	height: 6px;
	background: var(--bg-tertiary);
	border-radius: 3px;
	outline: none;
	-webkit-appearance: none;
	appearance: none;
	cursor: pointer;
}

.slider::-webkit-slider-thumb {
	-webkit-appearance: none;
	appearance: none;
	width: 18px;
	height: 18px;
	background: var(--primary-green);
	border-radius: 50%;
	cursor: pointer;
	box-shadow: 0 2px 8px rgba(16, 185, 129, 0.4);
	transition: all 0.3s ease;
}

.slider::-webkit-slider-thumb:hover {
	transform: scale(1.2);
	box-shadow: 0 4px 12px rgba(16, 185, 129, 0.6);
}

.slider::-moz-range-thumb {
	width: 18px;
	height: 18px;
	background: var(--primary-green);
	border: none;
	border-radius: 50%;
	cursor: pointer;
	box-shadow: 0 2px 8px rgba(16, 185, 129, 0.4);
	transition: all 0.3s ease;
}

.slider::-moz-range-thumb:hover {
	transform: scale(1.2);
	box-shadow: 0 4px 12px rgba(16, 185, 129, 0.6);
}

.range-labels {
	display: flex;
	justify-content: space-between;
	margin-top: 0.5rem;
	font-size: 0.75rem;
	color: var(--text-muted);
}

.option-info {
	display: flex;
	gap: 0.75rem;
	padding: 1rem;
	background: rgba(16, 185, 129, 0.05);
	border-radius: 8px;
	border: 1px solid rgba(16, 185, 129, 0.2);
}

.info-icon {
	width: 20px;
	height: 20px;
	color: var(--primary-green);
	flex-shrink: 0;
	margin-top: 0.125rem;
}

.info-text {
	font-size: 0.875rem;
	color: var(--text-secondary);
	line-height: 1.5;
	margin: 0;
}

.slide-down-enter-active,
.slide-down-leave-active {
	transition: all 0.3s ease;
	max-height: 500px;
	overflow: hidden;
}

.slide-down-enter-from,
.slide-down-leave-to {
	opacity: 0;
	max-height: 0;
	transform: translateY(-10px);
}

@media (max-width: 768px) {
	.search-input-wrapper {
		flex-wrap: wrap;
		padding: 1rem;
	}

	.search-input {
		width: 100%;
		margin-bottom: 0.5rem;
	}

	.btn-search {
		width: 100%;
		justify-content: center;
	}

	.btn-advanced {
		width: 100%;
		justify-content: center;
	}
}
</style>
