export const isMock = import.meta.env.VITE_MOCK === 'true'
export const isLegacy = !isMock && import.meta.env.VITE_STUDENT_API !== 'v1'
export const sessionKey = `zhiyuan.session.${isMock ? 'mock' : 'real'}`
export const environmentLabel = isMock ? 'Mock 演示 · 示例数据' : isLegacy ? '现有后端 · v0 业务接口' : 'v1 接口联调'
