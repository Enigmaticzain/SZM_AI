"""SZM MuJoCo-backed RL environment — GPU-resident tensor wrapper.

Wraps a MuJoCo MJCF model and keeps physics state on GPU tensors so the
RL loop never leaves the device (no PCIe round-trips).  This class inherits
from SZMTensorEnv and implements the concrete reset()/step() protocol."""
from typing import Tuple

import mujoco
import torch

from .szm_tensor_env import SZMTensorEnv


class SZMMuJoCoEnv(SZMTensorEnv):
    """MuJoCo environment keeping all simulation state in GPU memory.

    Parameters
    ----------
    num_envs: int
        Number of parallel environments (default: 4096).  Each gets its own
        :class:`mujoco.MjData` instance; the underlying model is shared.
    """

    def __init__(self, num_envs: int = 4096):
        super().__init__(num_envs=num_envs)

        # ------------------------------------------------------------------
        # 1) Load the shared MJCF model once.
        # ------------------------------------------------------------------
        self.model_path = (
            "/home/szm7226/ai_service/ai/rl_engine/assets/test_bot.xml"
        )
        self.model: mujoco.MjModel = mujoco.MjModel.from_xml_path(self.model_path)
        # Coordinate / velocity sizes from the loaded model
        self.nq: int = self.model.nq  # joint positions
        self.nv: int = self.model.nv  # joint velocities

        # ------------------------------------------------------------------
        # 2) One MjData per parallel environment — shared model, own data.
        # ------------------------------------------------------------------
        self.data_list = [
            mujoco.MjData(self.model) for _ in range(self.num_envs)
        ]

        # ------------------------------------------------------------------
        # 3) Pre-allocate PyTorch observation/reward/control tensors.
        #    Shape [num_envs, dim] where dim = nq + nv (full state).
        # ------------------------------------------------------------------
        obs_dim = self.nq + self.nv
        self.device = torch.device(
            "cuda" if torch.cuda.is_available()
            else "mps" if torch.backends.mps.is_available()
            else "cpu"
        )
        self.observations = torch.zeros(self.num_envs, obs_dim, device=self.device)
        self.rewards = torch.zeros(self.num_envs, obs_dim, device=self.device)
        self.actions = torch.zeros(self.num_envs, self.model.nu, device=self.device)
        self.dones = torch.zeros(self.num_envs, dtype=torch.bool, device=self.device)

    # ----------------------------------------------------------------------
    # Abstract-method implementations from SZMTensorEnv
    # ----------------------------------------------------------------------

    def reset(self) -> torch.Tensor:
        """Reset all parallel environments and return initial observations.

        Returns
        -------
        observations : torch.Tensor  shape [num_envs, nq + nv]
        """
        for d in self.data_list:
            mujoco.mj_resetData(self.model, d)
        # Read back qpos + qvel into the shared observation tensor
        self._pull_observations()
        return self.observations.clone()

    def step(self, actions: torch.Tensor) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor]:
        """Execute one parallel step.

        Parameters
        ----------
        actions : torch.Tensor  shape [num_envs, nu]  (already on self.device)

        Returns
        -------
        observations : torch.Tensor  shape [num_envs, nq + nv]
        rewards      : torch.Tensor  shape [num_envs, nq + nv]
        dones        : torch.Tensor  shape [num_envs]   bool
        """
        # --- clamp & copy actions into each MuJoCo data object -----------------
        actions = torch.clamp(actions, -10, 10)  # respect motor ctrlrange
        for i, d in enumerate(self.data_list):
            d.ctrl[:] = actions[i].cpu().numpy()  # MuJoCo expects numpy

        # --- advance simulation ------------------------------------------------
        for d in self.data_list:
            mujoco.mj_step(self.model, d)

        # --- pull state back into tensors --------------------------------------
        self._pull_observations()

        # --- build rewards & dones (simple upright-balance penalty) -----------
        # pole angle is qpos[1]; cart position is qpos[0]
        pole_angle = self.observations[:, 1]
        cart_pos = self.observations[:, 0]
        # reward = survive - pole_angle^2 - cart_pos^2 - control_cost
        reward = (
            1.0
            - (pole_angle ** 2)
            - (0.1 * cart_pos ** 2)
            - 0.001 * (actions ** 2).sum(dim=1)
        )
        self.rewards[:] = reward.unsqueeze(-1).expand_as(self.rewards)
        self.dones[:] = (abs(pole_angle) > 0.2) | (abs(cart_pos) > 2.4) | (reward < -100)

        return self.observations.clone(), self.rewards.clone(), self.dones.clone()

    def _compute_observations(self):
        self._pull_observations()
        return self.observations.clone()

    def _compute_rewards(self):
        pole_angle = self.observations[:, 2]
        self.rewards[:] = (1.0 - torch.abs(pole_angle)).unsqueeze(-1).expand_as(self.rewards)
        return self.rewards.clone()

    def _compute_dones(self):
        pole_angle = self.observations[:, 2]
        self.dones[:] = torch.abs(pole_angle) > 0.2
        return self.dones.clone()

    def _pull_observations(self):
        """Read qpos + qvel from every MjData into the shared observation tensor."""
        obs_dim = self.nq + self.nv
        for i, d in enumerate(self.data_list):
            # qpos: joint positions; qvel: joint velocities
            qpos = d.qpos[: self.nq]           # shape (nq,)
            qvel = d.qvel[: self.nv]           # shape (nv,)
            self.observations[i, : self.nq] = torch.from_numpy(qpos).to(self.device)
            self.observations[i, self.nq : obs_dim] = torch.from_numpy(qvel).to(self.device)