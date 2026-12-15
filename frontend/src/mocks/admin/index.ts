// 7 号可在这里添加管理端 Mock。path 已含 /api/v1；返回 null 交给学生端处理。
export async function adminMock(_path: string, _init: RequestInit): Promise<Response | null> { return null }
