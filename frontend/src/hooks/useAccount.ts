import { useMutation } from '@tanstack/react-query'
import { changePassword, updateProfile, type ApiError, type InfraUser } from '@/lib/api'

export function useUpdateProfile() {
  return useMutation<InfraUser, ApiError, string>({ mutationFn: updateProfile })
}

export interface PasswordChangeVariables {
  currentPassword: string
  newPassword: string
}

export function useChangePassword() {
  return useMutation<InfraUser, ApiError, PasswordChangeVariables>({
    mutationFn: ({ currentPassword, newPassword }) => changePassword(currentPassword, newPassword),
  })
}
