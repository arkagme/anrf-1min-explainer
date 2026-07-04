import axios from "axios";

const api = axios.create({ baseURL: "/api" });

export const fetchProjects = (params) =>
  api.get("/projects", { params }).then(r => r.data);

export const getProject = (id) =>
  api.get(`/projects/${id}`).then(r => r.data);

export const fetchDetails = (id) =>
  api.post(`/projects/${id}/fetch-details`).then(r => r.data);

export const generateScript = (id) =>
  api.post(`/projects/${id}/generate-script`).then(r => r.data);

export const saveScript = (id, payload) =>
  api.put(`/projects/${id}/script`, payload).then(r => r.data);

export const startVideoGen = (id) =>
  api.post(`/projects/${id}/generate-video`).then(r => r.data);
