<script setup>
import axios from 'axios'
import { onBeforeUnmount, onMounted, ref } from 'vue'

const status = ref('checking')
const collectionInfo = ref(null)

const checkHealth = async () => {
	try {
		const response = await axios.get('/api/health')
		status.value = response.data.collection_exists ? 'healthy' : 'no-collection'
		collectionInfo.value = response.data.collection_info
	} catch (error) {
		status.value = 'error'
		console.error('Health check failed:', error)
	}
}

let healthCheckInterval

onMounted(() => {
	checkHealth()
	healthCheckInterval = window.setInterval(checkHealth, 30000)
})

onBeforeUnmount(() => {
	window.clearInterval(healthCheckInterval)
})

const getStatusColor = () => {
	switch (status.value) {
		case 'healthy':
			return 'green'
		case 'checking':
			return 'gray'
		case 'no-collection':
			return 'orange'
		case 'error':
			return 'red'
		default:
			return 'gray'
	}
}

const getStatusText = () => {
	switch (status.value) {
		case 'healthy':
			return 'Connected'
		case 'checking':
			return 'Checking...'
		case 'no-collection':
			return 'Not Initialized'
		case 'error':
			return 'Error'
		default:
			return 'Unknown'
	}
}
</script>

<template>
	<div class="status-indicator">
		<div class="status-dot" :class="getStatusColor()"></div>
		<div class="status-info">
			<span class="status-text">{{ getStatusText() }}</span>
			<span
				v-if="collectionInfo && status === 'healthy'"
				class="status-details"
			>
				{{ collectionInfo.points_count }} vector chunks
			</span>
		</div>
	</div>
</template>

<style scoped>
.status-indicator {
	display: flex;
	align-items: center;
	gap: 0.75rem;
	padding: 0.75rem 1rem;
	background: var(--bg-primary);
	border: 1px solid var(--border-color);
	border-radius: 8px;
}

.status-dot {
	width: 10px;
	height: 10px;
	border-radius: 50%;
	position: relative;
}

.status-dot::before {
	content: '';
	position: absolute;
	inset: -4px;
	border-radius: 50%;
	opacity: 0.3;
	animation: pulse 2s ease-in-out infinite;
}

.status-dot.green {
	background: var(--success);
}

.status-dot.green::before {
	background: var(--success);
}

.status-dot.orange {
	background: var(--warning);
}

.status-dot.orange::before {
	background: var(--warning);
}

.status-dot.red {
	background: var(--error);
}

.status-dot.red::before {
	background: var(--error);
}

.status-dot.gray {
	background: var(--text-muted);
}

.status-dot.gray::before {
	background: var(--text-muted);
}

.status-info {
	display: flex;
	flex-direction: column;
	gap: 0.125rem;
}

.status-text {
	font-size: 0.875rem;
	font-weight: 600;
	color: var(--text-primary);
}

.status-details {
	font-size: 0.75rem;
	color: var(--text-muted);
}

@media (max-width: 768px) {
	.status-indicator {
		width: 100%;
		justify-content: center;
	}
}
</style>
