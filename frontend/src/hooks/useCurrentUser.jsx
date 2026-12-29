import { useEffect } from 'react'
import { useDispatch, useSelector } from 'react-redux'
import { fetchMe } from '../features/auth.api.js'
import { userCleared, userLoaded } from '../redux/user.slice.js'

export function useCurrentUser() {
  const dispatch = useDispatch()
  useEffect(() => {
    fetchMe().then(
      (user) => dispatch(userLoaded(user)),
      () => dispatch(userCleared()),
    )
  }, [dispatch])
  return useSelector((state) => state.user)
}
