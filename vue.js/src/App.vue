<script setup>
import axios from 'axios'
import { computed, onMounted, ref } from 'vue'
import FileUpload from './components/FileUpload.vue'
import DocumentPreview from './components/DocumentPreview.vue'
import SearchBar from './components/SearchBar.vue'
import SearchResults from './components/SearchResults.vue'
import StatusIndicator from './components/StatusIndicator.vue'

const searchResults = ref([])
const isSearching = ref(false)
const uploadedFiles = ref([])
const activeTab = ref('upload')
const isLoadingDocuments = ref(false)
const previewedDocument = ref(null)

const hasIndexedFiles = computed(() => uploadedFiles.value.length > 0)

const handleSearchResults = results => {
	searchResults.value = results
}

const handleSearchStart = () => {
	isSearching.value = true
}

const handleSearchEnd = () => {
	isSearching.value = false
}

const handleFilesUploaded = files => {
	const filesById = new Map(uploadedFiles.value.map(file => [file.id, file]))
	files.forEach(file => filesById.set(file.id, file))
	uploadedFiles.value = [...filesById.values()]
}

const switchTab = tab => {
	activeTab.value = tab
}

const openPreview = document => {
	if (document?.id) previewedDocument.value = document
}

const loadIndexedDocuments = async () => {
	isLoadingDocuments.value = true
	try {
		const response = await axios.get('/api/documents', {
			params: { limit: 500 },
		})
		if (response.data.success && response.data.documents) {
			uploadedFiles.value = response.data.documents.map(doc => ({
				id: doc.id,
				name: doc.name || doc.filename || 'Unknown document',
				mediaType: doc.media_type || doc.content_type,
				chunks: doc.chunks ?? 0,
				timestamp: doc.indexed_at
					? new Date(doc.indexed_at * 1000).toLocaleString()
					: 'Unknown time',
			}))
		}
	} catch (error) {
		console.error('Failed to load indexed documents:', error)
	} finally {
		isLoadingDocuments.value = false
	}
}

// Load documents when component mounts
onMounted(() => {
	loadIndexedDocuments()
})
</script>

<template>
	<div class="app">
		<!-- Header -->
		<header class="header">
			<div class="container">
				<div class="header-content">
					<div class="logo">
						<svg
							class="logo-icon"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
						>
							<path
								stroke-linecap="round"
								stroke-linejoin="round"
								stroke-width="2"
								d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
							/>
						</svg>
						<div>
							<h1 class="logo-title">RAG Embedding Search</h1>
							<p class="logo-subtitle">Semantic Document Search</p>
						</div>
					</div>
					<StatusIndicator />
				</div>
			</div>
		</header>

		<!-- Main Content -->
		<main class="main">
			<div class="container">
				<!-- Tab Navigation -->
				<div class="tabs">
					<button
						class="tab"
						:class="{ active: activeTab === 'upload' }"
						@click="switchTab('upload')"
					>
						<svg
							class="tab-icon"
							viewBox="0 0 24 24"
							fill="none"
							stroke="currentColor"
						>
							<path
								stroke-linecap="round"
								stroke-linejoin="round"
								stroke-width="2"
								d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
							/>
						</svg>
						Upload Files
					</button>
					<button
						class="tab"
						:class="{ active: activeTab === 'search' }"
						@click="switchTab('search')"
					>
						<svg
							class="tab-icon"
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
						Search Documents
					</button>
				</div>

				<!-- Upload Section -->
				<div v-show="activeTab === 'upload'" class="section">
					<FileUpload @files-uploaded="handleFilesUploaded" />

					<!-- Uploaded Files List -->
					<div v-if="uploadedFiles.length > 0" class="uploaded-files">
						<h3 class="section-title">
							<svg
								class="section-icon"
								viewBox="0 0 24 24"
								fill="none"
								stroke="currentColor"
							>
								<path
									stroke-linecap="round"
									stroke-linejoin="round"
									stroke-width="2"
									d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"
								/>
							</svg>
							Indexed Documents ({{ uploadedFiles.length }})
						</h3>
						<div class="file-list">
							<div
								v-for="file in uploadedFiles"
								:key="file.id"
								class="file-item"
							>
								<svg
									class="file-icon"
									viewBox="0 0 24 24"
									fill="none"
									stroke="currentColor"
								>
									<path
										stroke-linecap="round"
										stroke-linejoin="round"
										stroke-width="2"
										d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
									/>
								</svg>
								<div class="file-info">
									<span class="file-name">{{ file.name }}</span>
									<span class="file-meta"
										>{{ file.chunks }} chunks • {{ file.timestamp }}</span
									>
								</div>
								<button class="preview-button" type="button" @click="openPreview(file)">
									Preview
								</button>
								<span class="file-status">
									<svg
										class="check-icon"
										viewBox="0 0 20 20"
										fill="currentColor"
									>
										<path
											fill-rule="evenodd"
											d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z"
											clip-rule="evenodd"
										/>
									</svg>
									Indexed
								</span>
							</div>
						</div>
					</div>
				</div>

				<!-- Search Section -->
				<div v-show="activeTab === 'search'" class="section">
					<div v-if="!hasIndexedFiles" class="empty-state">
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
								d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
							/>
						</svg>
						<h3 class="empty-title">No Documents Indexed</h3>
						<p class="empty-text">
							Upload some documents first to start searching
						</p>
						<button class="btn-primary" @click="switchTab('upload')">
							<svg
								class="btn-icon"
								viewBox="0 0 24 24"
								fill="none"
								stroke="currentColor"
							>
								<path
									stroke-linecap="round"
									stroke-linejoin="round"
									stroke-width="2"
									d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12"
								/>
							</svg>
							Upload Documents
						</button>
					</div>

					<div v-else>
						<SearchBar
							@search-results="handleSearchResults"
							@search-start="handleSearchStart"
							@search-end="handleSearchEnd"
						/>
						<SearchResults
							:results="searchResults"
							:is-loading="isSearching"
							@preview="openPreview"
						/>
					</div>
				</div>
			</div>
		</main>
		<DocumentPreview
			v-if="previewedDocument"
			:document="previewedDocument"
			@close="previewedDocument = null"
		/>

		<!-- Footer -->
		<footer class="footer">
			<div class="container">
				<p class="footer-text">
					RAG Embedding Search System • Built with Vue.js & FastAPI
				</p>
			</div>
		</footer>
	</div>
</template>

<style scoped>
.app {
	min-height: 100vh;
	display: flex;
	flex-direction: column;
}

.header {
	background: var(--bg-secondary);
	border-bottom: 1px solid var(--border-color);
	padding: 1.5rem 0;
	backdrop-filter: blur(10px);
}

.container {
	max-width: 1200px;
	margin: 0 auto;
	padding: 0 2rem;
}

.header-content {
	display: flex;
	justify-content: space-between;
	align-items: center;
}

.logo {
	display: flex;
	align-items: center;
	gap: 1rem;
}

.logo-icon {
	width: 48px;
	height: 48px;
	color: var(--primary-green);
	filter: drop-shadow(0 0 10px rgba(16, 185, 129, 0.3));
}

.logo-title {
	font-size: 1.5rem;
	font-weight: 700;
	color: var(--text-primary);
	margin: 0;
}

.logo-subtitle {
	font-size: 0.875rem;
	color: var(--text-muted);
	margin: 0;
}

.main {
	flex: 1;
	padding: 3rem 0;
}

.tabs {
	display: flex;
	gap: 1rem;
	margin-bottom: 2rem;
	border-bottom: 1px solid var(--border-color);
}

.tab {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	padding: 1rem 1.5rem;
	background: none;
	border: none;
	color: var(--text-muted);
	font-size: 1rem;
	font-weight: 500;
	cursor: pointer;
	transition: all 0.3s ease;
	position: relative;
	border-bottom: 2px solid transparent;
}

.tab:hover {
	color: var(--primary-light);
}

.tab.active {
	color: var(--primary-green);
	border-bottom-color: var(--primary-green);
}

.tab-icon {
	width: 20px;
	height: 20px;
}

.section {
	animation: fadeIn 0.5s ease-out;
}

.section-title {
	display: flex;
	align-items: center;
	gap: 0.75rem;
	font-size: 1.25rem;
	font-weight: 600;
	color: var(--text-primary);
	margin: 2rem 0 1rem;
}

.section-icon {
	width: 24px;
	height: 24px;
	color: var(--primary-green);
}

.uploaded-files {
	margin-top: 3rem;
}

.file-list {
	display: flex;
	flex-direction: column;
	gap: 0.75rem;
}

.file-item {
	display: flex;
	align-items: center;
	gap: 1rem;
	padding: 1rem;
	background: var(--bg-secondary);
	border: 1px solid var(--border-color);
	border-radius: 12px;
	transition: all 0.3s ease;
}

.file-item:hover {
	border-color: var(--primary-green);
	transform: translateX(4px);
}

.file-icon {
	width: 40px;
	height: 40px;
	color: var(--primary-green);
	flex-shrink: 0;
}

.file-info {
	flex: 1;
	display: flex;
	flex-direction: column;
	gap: 0.25rem;
}

.file-name {
	font-weight: 500;
	color: var(--text-primary);
}

.file-meta {
	font-size: 0.875rem;
	color: var(--text-muted);
}

.file-status {
	display: flex;
	align-items: center;
	gap: 0.5rem;
	padding: 0.5rem 1rem;
	background: rgba(16, 185, 129, 0.1);
	border-radius: 20px;
	color: var(--success);
	font-size: 0.875rem;
	font-weight: 500;
}

.preview-button {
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

.check-icon {
	width: 16px;
	height: 16px;
}

.empty-state {
	display: flex;
	flex-direction: column;
	align-items: center;
	justify-content: center;
	padding: 4rem 2rem;
	text-align: center;
}

.empty-icon {
	width: 80px;
	height: 80px;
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
	margin-bottom: 2rem;
}

.btn-primary {
	display: inline-flex;
	align-items: center;
	gap: 0.5rem;
	padding: 0.75rem 1.5rem;
	background: var(--primary-green);
	color: white;
	border: none;
	border-radius: 8px;
	font-size: 1rem;
	font-weight: 500;
	cursor: pointer;
	transition: all 0.3s ease;
}

.btn-primary:hover {
	background: var(--primary-dark);
	transform: translateY(-2px);
	box-shadow: 0 4px 12px rgba(16, 185, 129, 0.3);
}

.btn-icon {
	width: 20px;
	height: 20px;
}

.footer {
	background: var(--bg-secondary);
	border-top: 1px solid var(--border-color);
	padding: 2rem 0;
	margin-top: auto;
}

.footer-text {
	text-align: center;
	color: var(--text-muted);
	font-size: 0.875rem;
}

@media (max-width: 768px) {
	.container {
		padding: 0 1rem;
	}

	.header-content {
		flex-direction: column;
		gap: 1rem;
		text-align: center;
	}

	.tabs {
		flex-direction: column;
		gap: 0;
	}

	.tab {
		justify-content: center;
		border-bottom: 1px solid var(--border-color);
	}

	.file-item {
		flex-direction: column;
		text-align: center;
	}

	.file-status {
		width: 100%;
		justify-content: center;
	}

	.preview-button {
		width: 100%;
	}
}
</style>
