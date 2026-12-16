<script setup lang="ts">
import { RouterLink } from 'vue-router'

const sections = [
  {
    to: '/agentes',
    title: 'Agentes',
    desc: 'Estado de agentes, sesiones Devin y ejecución de tareas',
  },
  {
    to: '/manage/automatizaciones',
    title: 'Automatizaciones',
    desc: 'Jobs de autopilots: estado, rewards y control de procesos',
  },
  {
    to: '/sistema/remoto',
    title: 'Control remoto',
    desc: 'Dispositivos emparejados, comandos pendientes y aprobaciones',
  },
  {
    to: '/sistema/logs',
    title: 'Logs',
    desc: 'Auditoría de acciones y eventos del sistema',
  },
  {
    to: '/sistema/notificaciones',
    title: 'Notificaciones',
    desc: 'Bandeja de alertas, pagos y eventos internos',
  },
  {
    to: '/sistema/servicios',
    title: 'Servicios',
    desc: 'Estado de servicios, integraciones y configuración',
  },
]
</script>

<template>
  <div class="space-y-4">
    <div>
      <h2 class="text-lg font-semibold">Sistema</h2>
      <p class="text-sm text-muted-foreground">
        Agentes, automatizaciones, servicios y configuración de OWNEX.
      </p>
    </div>
    <div class="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <RouterLink
        v-for="s in sections"
        :key="s.to"
        :to="s.to"
        class="rounded-lg border border-border bg-surface p-4 transition-colors hover:border-primary/50 hover:bg-surface-hover"
      >
        <div class="text-sm font-semibold">{{ s.title }}</div>
        <div class="mt-1 text-xs text-muted-foreground">{{ s.desc }}</div>
      </RouterLink>
    </div>
  </div>
</template>
