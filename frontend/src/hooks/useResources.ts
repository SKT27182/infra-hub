import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  createPostgresDatabase,
  createRustFSBucket,
  dropMongoDatabase,
  dropOpenSearchIndex,
  dropPostgresDatabase,
  dropQdrantCollection,
  dropRustFSBucket,
  type ApiError,
  type ResourceCreated,
} from '@/lib/api'
import { invalidateService, notifyFailure } from '@/hooks/useServices'

interface DropOptions {
  service: string
  /** "database", "bucket"... for toasts. */
  noun: string
  /** Past tense of the verb on the button: "dropped" or "deleted". */
  past: string
  mutationFn: (name: string) => Promise<void>
}

/** Drop/delete one resource; refreshes the service's info and the dashboard contents. */
function useDropResource({ service, noun, past, mutationFn }: DropOptions) {
  const queryClient = useQueryClient()
  return useMutation<void, ApiError, string>({
    mutationFn,
    onSuccess: (_result, name) => {
      toast.success(`${capitalize(noun)} ${name} ${past}`)
      return invalidateService(queryClient, service)
    },
    onError: (error, name) => notifyFailure(`Could not ${verbFor(past)} ${noun} ${name}`, error),
  })
}

function capitalize(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function verbFor(past: string): string {
  return past === 'dropped' ? 'drop' : 'delete'
}

/** Create a resource; errors are left to the caller so the dialog can show them inline. */
function useCreateResource(
  service: string,
  noun: string,
  mutationFn: (name: string) => Promise<ResourceCreated>,
) {
  const queryClient = useQueryClient()
  return useMutation<ResourceCreated, ApiError, string>({
    mutationFn,
    onSuccess: () => {
      toast.success(`${capitalize(noun)} created`)
      return invalidateService(queryClient, service)
    },
  })
}

export const useDropPostgresDatabase = () =>
  useDropResource({
    service: 'postgres',
    noun: 'database',
    past: 'dropped',
    mutationFn: dropPostgresDatabase,
  })
export const useDropMongoDatabase = () =>
  useDropResource({
    service: 'mongodb',
    noun: 'database',
    past: 'dropped',
    mutationFn: dropMongoDatabase,
  })
export const useDropQdrantCollection = () =>
  useDropResource({
    service: 'qdrant',
    noun: 'collection',
    past: 'deleted',
    mutationFn: dropQdrantCollection,
  })
export const useDropRustFSBucket = () =>
  useDropResource({
    service: 'rustfs',
    noun: 'bucket',
    past: 'deleted',
    mutationFn: dropRustFSBucket,
  })
export const useDropOpenSearchIndex = () =>
  useDropResource({
    service: 'opensearch',
    noun: 'index',
    past: 'deleted',
    mutationFn: dropOpenSearchIndex,
  })

export const useCreatePostgresDatabase = () =>
  useCreateResource('postgres', 'database', createPostgresDatabase)
export const useCreateRustFSBucket = () => useCreateResource('rustfs', 'bucket', createRustFSBucket)
