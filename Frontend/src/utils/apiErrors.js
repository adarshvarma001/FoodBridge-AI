export class ApiError extends Error {
  constructor(message, { code, status, details, requestId } = {}) {
    super(message);
    this.name = 'ApiError';
    this.code = code;
    this.status = status;
    this.details = details;
    this.requestId = requestId;
  }
}

export function normalizeApiError(error) {
  if (error instanceof ApiError) return error;

  const { status, data } = error.response || {};
  if (data?.success === false) {
    return new ApiError(data.message, {
      code: data.error?.code,
      status,
      details: data.error?.details,
      requestId: data.request_id,
    });
  }
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
    return new ApiError('The server took too long to respond. Please try again.', { code: 'TIMEOUT' });
  }
  if (error.request && !error.response) {
    return new ApiError('Unable to reach FoodBridge. Check your connection and try again.', { code: 'NETWORK_ERROR' });
  }
  return new ApiError('The request could not be completed. Please try again.', { status });
}

export function unwrapResponse({ data, status }) {
  if (data?.success !== true || !Object.hasOwn(data, 'data')) {
    throw normalizeApiError({ response: { data, status } });
  }
  return data.data;
}
